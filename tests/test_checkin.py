from datetime import date, datetime

import pytest

from app import services
from app.models import Attendance, Session, Student
from conftest import country_id, make_student


@pytest.fixture()
def sess(world):
    world["ca"].qr_checkin_enabled = True
    services.commit()
    return Session.query.filter_by(class_id=world["ca"].id, date=date(2026, 5, 4)).one()  # starts 18:00 UTC


def at(freeze, h, m):
    freeze(datetime(2026, 5, 4, h, m))


def test_window_states(sess, freeze):
    at(freeze, 17, 30); assert services.checkin_state(sess) == "not_open"
    at(freeze, 17, 45); assert services.checkin_state(sess) == "open"
    at(freeze, 18, 30); assert services.checkin_state(sess) == "open"
    at(freeze, 18, 31); assert services.checkin_state(sess) == "closed"


def test_disabled_and_cancelled(world, sess, freeze):
    at(freeze, 18, 0)
    services.set_session_status(sess, "cancelled", world["ta"])
    assert services.checkin_state(sess) == "cancelled"
    world["ca"].qr_checkin_enabled = False
    assert services.checkin_state(sess) == "disabled"


def test_present_then_late_cutoff(world, sess, freeze):
    at(freeze, 18, 5)
    r = services.self_checkin(sess, "Aoife Murphy", "+353 86 111 1111")
    assert r.status == "present" and r.enrolled and r.student_id == world["s1"].id
    assert r.submitted_mobile == "+353861111111" and r.source == "self" and r.recorded_by_user_id is None
    at(freeze, 18, 20)
    r2 = services.self_checkin(sess, "Cian Byrne", "+353862222222")
    assert r2.status == "late"  # late after 15 minutes


def test_duplicate_blocked(sess, freeze):
    at(freeze, 18, 0)
    services.self_checkin(sess, "Aoife Murphy", "+353861111111")
    with pytest.raises(services.ServiceError, match="duplicate"):
        services.self_checkin(sess, "Aoife Murphy", "+353861111111")


def test_duplicate_blocked_after_teacher_marked(world, sess, freeze):
    at(freeze, 18, 0)
    services.record(sess, world["s1"], "absent", world["ta"])
    with pytest.raises(services.ServiceError, match="duplicate"):
        services.self_checkin(sess, "Aoife Murphy", "+353861111111")


def test_unknown_mobile_accepted_and_flagged_then_resolved_with_email_and_nationality(world, sess, freeze):
    at(freeze, 18, 0)
    r = services.self_checkin(sess, "Stranger Person", "+447700900123")
    assert r.student_id is None and r.enrolled is False
    with pytest.raises(services.ServiceError, match="email"):
        services.resolve_unmatched(r, world["ta"])  # registering needs an email and nationality
    services.resolve_unmatched(r, world["ta"], "stranger@x.test", country_id("GB"))
    services.commit()
    assert r.enrolled and r.student_id
    st = services.get_student(r.student_id)
    assert st.mobile == "+447700900123" and st.country.code == "GB"
    assert any(e.student_id == r.student_id for e in world["ca"].current_enrolments)


def test_registered_but_not_enrolled_is_flagged(world, sess, freeze):
    at(freeze, 18, 0)
    new = make_student(world["a"], "Reg Student", "reg@x.test", "+353864444444")
    r = services.self_checkin(sess, "Reg Student", "+353864444444")
    assert r.student_id == new.id and r.enrolled is False


def test_reject_keeps_the_record(world, sess, freeze):
    at(freeze, 18, 0)
    r = services.self_checkin(sess, "Prank", "+447700900999")
    services.reject_checkin(r, world["ta"])
    services.commit()
    assert services.get_attendance(r.id).status == "rejected"
    with pytest.raises(services.ServiceError, match="rejected"):
        services.resolve_unmatched(r, world["ta"], "p@x.test", country_id())


def test_only_self_checkins_can_be_rejected(world, sess, freeze):
    at(freeze, 18, 0)
    row = services.record(sess, world["s1"], "present", world["ta"])
    with pytest.raises(services.ServiceError):
        services.reject_checkin(row, world["ta"])


def test_validation(sess, freeze):
    at(freeze, 18, 0)
    with pytest.raises(services.ServiceError, match="invalid_name"):
        services.self_checkin(sess, "  ", "+353861111111")
    with pytest.raises(services.ServiceError, match="invalid_mobile"):
        services.self_checkin(sess, "A", "0861111111")  # no country code


def test_tokens_are_long_and_unique(world, sess):
    services.ensure_sessions(world["ca"])
    for s in world["ca"].sessions:
        services.ensure_qr_token(s)
    services.commit()
    toks = [s.qr_token for s in world["ca"].sessions]
    assert len(toks) == len(set(toks)) and all(len(t) >= 32 for t in toks)


def test_public_page_and_post(app, world, sess, freeze):
    at(freeze, 18, 0)
    services.ensure_qr_token(sess)
    services.commit()
    c = app.test_client()
    page = c.get(f"/checkin/{sess.qr_token}")
    assert page.status_code == 200 and b"Full name" in page.data and b"recorded" in page.data
    ok = c.post(f"/checkin/{sess.qr_token}", data={"name": "Aoife Murphy", "mobile": "+353861111111"})
    assert b"checked in" in ok.data
    dup = c.post(f"/checkin/{sess.qr_token}", data={"name": "Aoife Murphy", "mobile": "+353861111111"})
    assert b"already checked in" in dup.data
    assert c.get("/checkin/not-a-token").status_code == 404
