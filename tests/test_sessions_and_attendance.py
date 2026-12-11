from datetime import date, datetime, time

import pytest

from app import services
from app.extensions import db
from app.models import Attendance, AuditLog, Enrolment, Session
from conftest import make_class, make_student


def _dates(cls):
    return [s.date for s in Session.query.filter_by(class_id=cls.id).order_by(Session.date)]


def test_sessions_generated_weekly_rolling_window(world):
    dates = _dates(world["ca"])
    assert dates[0] == date(2026, 4, 6)
    assert dates[-1] == date(2026, 7, 27)  # today (4 May) + 12 weeks = 27 Jul, a Monday
    assert all(d.weekday() == 0 for d in dates)


def test_sessions_store_their_organisation(world):
    assert {s.organisation_id for s in world["ca"].sessions} == {world["a"].id}


def test_ensure_sessions_is_idempotent(world):
    assert services.ensure_sessions(world["ca"]) == 0


def test_weekly_class_stops_at_its_end_date(world):
    c = make_class(world["a"], world["ta"], "Short", first=date(2026, 5, 4), end_date=date(2026, 5, 25))
    services.commit()
    assert _dates(c) == [date(2026, 5, 4), date(2026, 5, 11), date(2026, 5, 18), date(2026, 5, 25)]


def test_one_off_class_has_exactly_one_session(world):
    c = make_class(world["a"], world["ta"], "Open day", class_type="one-off", weekday=None,
                   first=date(2026, 5, 20))
    services.commit()
    assert _dates(c) == [date(2026, 5, 20)]
    assert services.ensure_sessions(c) == 0


def test_sessions_use_local_time_across_dst(world):
    ca = world["ca"]
    s_before = Session.query.filter_by(class_id=ca.id, date=date(2026, 4, 6)).one()
    assert s_before.starts_at == datetime(2026, 4, 6, 18, 0)  # IST: 19:00 local = 18:00 UTC
    c = make_class(world["a"], world["ta"], "Winter", first=date(2026, 3, 16))
    got = {s.date: s.starts_at.hour for s in Session.query.filter_by(class_id=c.id)}
    assert got[date(2026, 3, 23)] == 19 and got[date(2026, 3, 30)] == 18


def test_top_up_rolls_forward(world, freeze):
    freeze(datetime(2026, 6, 1, 12, 0))
    assert services.top_up_all() > 0
    assert _dates(world["ca"])[-1] == date(2026, 8, 24)


def test_end_class_cancels_future_keeps_everything(world):
    before = len(_dates(world["ca"]))
    services.end_class(world["ca"], world["ta"])
    services.commit()
    sessions = Session.query.filter_by(class_id=world["ca"].id).all()
    assert len(sessions) == before  # nothing deleted
    assert all(s.status == "cancelled" for s in sessions if s.date > date(2026, 5, 4))
    assert all(s.status == "scheduled" for s in sessions if s.date <= date(2026, 5, 4))
    assert world["ca"].active is False and world["ca"].end_date == date(2026, 5, 4)
    assert services.ensure_sessions(world["ca"]) == 0


def test_restoring_a_session_after_the_end_date_gives_friendly_error(world):
    services.end_class(world["ca"], world["ta"])
    services.commit()
    later = Session.query.filter_by(class_id=world["ca"].id, date=date(2026, 5, 11)).one()
    with pytest.raises(services.ServiceError, match="after the end date"):
        services.set_session_status(later, "scheduled", world["ta"])


def test_moving_the_end_date_earlier_cancels_later_sessions(world):
    ca = world["ca"]
    services.update_class(ca, {}, date(2026, 6, 1), world["ta"])
    services.commit()
    later = [s for s in ca.sessions if s.date > date(2026, 6, 1)]
    assert later and all(s.status == "cancelled" for s in later)
    assert ca.end_date == date(2026, 6, 1)


def test_end_date_cannot_cut_off_recorded_attendance(world):
    s = Session.query.filter_by(class_id=world["ca"].id, date=date(2026, 5, 4)).one()
    services.record(s, world["s1"], "present", world["ta"])
    with pytest.raises(services.ServiceError, match="Attendance is already recorded"):
        services.update_class(world["ca"], {}, date(2026, 4, 27), world["ta"])


def test_start_time_change_only_touches_future_without_attendance(world):
    ca = world["ca"]
    past = Session.query.filter_by(class_id=ca.id, date=date(2026, 4, 13)).one()
    kept = Session.query.filter_by(class_id=ca.id, date=date(2026, 5, 11)).one()
    services.record(past, world["s1"], "present", world["ta"])
    services.commit()
    old_start = past.starts_at
    services.update_class(ca, {"start_time": time(20, 0)}, ca.end_date, world["ta"])
    services.commit()
    assert past.starts_at == old_start
    assert kept.starts_at == datetime(2026, 5, 11, 19, 0)  # 20:00 IST


def test_database_trigger_rejects_session_on_wrong_weekday(world):
    db.session.add(Session(organisation_id=world["a"].id, class_id=world["ca"].id, date=date(2026, 5, 5),
                           starts_at=datetime(2026, 5, 5, 18, 0), status="scheduled"))
    with pytest.raises(services.ServiceError, match="not on the weekday"):
        services.commit()


def _session(world, d):
    return Session.query.filter_by(class_id=world["ca"].id, date=d).one()


def test_record_and_audit(world):
    s = _session(world, date(2026, 5, 4))
    services.record(s, world["s1"], "present", world["ta"])
    services.record(s, world["s1"], "late", world["ta"])
    services.commit()
    logs = AuditLog.query.filter_by(session_id=s.id).order_by(AuditLog.id).all()
    assert [a.action for a in logs] == ["attendance.create", "attendance.update"]
    assert all(a.student_id == world["s1"].id for a in logs)
    row = Attendance.query.filter_by(session_id=s.id, student_id=world["s1"].id).one()
    assert row.status == "late" and row.source == "teacher" and row.recorded_by_user_id == world["ta"].id
    assert row.organisation_id == world["a"].id


def test_excused_is_a_status(world):
    s = _session(world, date(2026, 5, 4))
    services.record(s, world["s1"], "excused", world["ta"])
    services.commit()
    assert Attendance.query.filter_by(session_id=s.id, student_id=world["s1"].id).one().status == "excused"


def test_attendance_cannot_be_cleared_only_corrected(world):
    s = _session(world, date(2026, 5, 4))
    services.record(s, world["s1"], "absent", world["ta"])
    with pytest.raises(services.ServiceError):
        services.record(s, world["s1"], "none", world["ta"])
    services.record(s, world["s1"], "present", world["ta"])
    services.commit()
    assert Attendance.query.filter_by(session_id=s.id, student_id=world["s1"].id).one().status == "present"


def test_future_and_cancelled_sessions_cannot_be_recorded(world):
    fut = _session(world, date(2026, 5, 11))
    with pytest.raises(services.ServiceError):
        services.record(fut, world["s1"], "present", world["ta"])
    today = _session(world, date(2026, 5, 4))
    services.set_session_status(today, "cancelled", world["ta"])
    with pytest.raises(services.ServiceError):
        services.record(today, world["s1"], "present", world["ta"])


def test_mark_all_present_skips_already_recorded(world):
    s = _session(world, date(2026, 5, 4))
    services.record(s, world["s1"], "absent", world["ta"])
    assert services.mark_all_present(s, world["ta"]) == 1
    services.commit()
    assert Attendance.query.filter_by(session_id=s.id, student_id=world["s1"].id).one().status == "absent"


def test_adding_non_enrolled_student_enrols_them(world):
    new = make_student(world["a"], "New Kid", "new@x.test")
    s = _session(world, date(2026, 5, 4))
    services.record(s, new, "present", world["ta"])
    services.commit()
    e = Enrolment.query.filter_by(class_id=world["ca"].id, student_id=new.id).one()
    assert e.start_date == date(2026, 5, 4) and e.end_date is None and e.organisation_id == world["a"].id


def test_unenrol_ends_the_enrolment_and_rejoin_works(world):
    ca, s1 = world["ca"], world["s1"]
    services.unenrol(ca, s1)
    services.commit()
    rows = Enrolment.query.filter_by(class_id=ca.id, student_id=s1.id).all()
    assert len(rows) == 1 and rows[0].end_date == date(2026, 5, 4)  # kept, marked ended
    assert services.enrol(ca, s1) is True
    services.commit()
    assert Enrolment.query.filter_by(class_id=ca.id, student_id=s1.id).count() == 2


def test_cannot_record_student_from_other_org(world):
    s = _session(world, date(2026, 5, 4))
    with pytest.raises(services.ServiceError):
        services.record(s, world["sb"], "present", world["ta"])


def test_csv_parse_and_import(world):
    text = ("name,email,mobile,nationality\n"
            "Aoife Murphy,aoife@x.test,+353861111111,Ireland\n"
            "New One,new@x.test,+353 87 555 0101,PL\n"
            "Bad,notanemail,+353875550102,IE\n"
            ",x@y.test,+353875550103,IE\n"
            "New One,NEW@x.test,+353875550104,IE\n"
            "No Mobile,nomob@x.test,0871234567,IE\n"
            "Mars,mars@x.test,+353875550105,Mars\n")
    rows = services.preview_import(world["a"].id, services.parse_csv(text))
    assert [r["status"] for r in rows] == ["existing", "new", "invalid", "invalid", "duplicate", "invalid", "invalid"]
    created, linked = services.apply_import(world["a"].id, rows, world["ca"], world["ta"])
    services.commit()
    assert (created, linked) == (1, 1)
    from app.models import Student
    new = Student.query.filter_by(organisation_id=world["a"].id, email="new@x.test").one()
    assert new.mobile == "+353875550101" and new.country.code == "PL"


def test_make_student_inactive_keeps_history(world):
    s = _session(world, date(2026, 5, 4))
    services.record(s, world["s1"], "present", world["ta"])
    services.commit()
    services.set_student_active(world["s1"], False, world["ta"])
    services.commit()
    assert world["s1"].active is False
    assert Attendance.query.filter_by(student_id=world["s1"].id).count() == 1  # nothing deleted
    assert services.open_enrolment(world["ca"], world["s1"]) is None  # enrolments ended
    with pytest.raises(services.ServiceError, match="inactive"):
        services.enrol(world["ca"], world["s1"])
    for log in AuditLog.query.all():
        assert "aoife" not in ((log.before or "") + (log.after or "") + log.action).lower()
