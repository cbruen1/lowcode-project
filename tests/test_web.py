from datetime import date

import pytest

from app import services
from app.extensions import db
from app.models import Class, Organisation, PlatformOwner, Session, Student, User
from conftest import login, make_org, make_teacher, next_mobile


def client_for(app, email):
    c = app.test_client()
    assert login(c, email).status_code == 302
    return c


def sid(world, key="ca", d=date(2026, 5, 4)):
    return Session.query.filter_by(class_id=world[key].id, date=d).one().id


# ---------- one admin ----------
def test_one_active_admin_per_org_enforced_by_database(world):
    db.session.add(User(organisation_id=world["a"].id, name="X", email="x@a.test", role="admin",
                        password_hash="x", mobile=next_mobile(), active=True, must_change_password=True))
    with pytest.raises(services.ServiceError, match="already has an active admin"):
        services.commit()


def test_replace_admin_keeps_old_admin_as_inactive_teacher(world):
    services.replace_admin(world["a"], "New Admin", "new@a.test", next_mobile(), None)
    services.commit()
    assert User.query.filter_by(organisation_id=world["a"].id, role="admin", active=True).count() == 1
    old = db.session.get(User, world["admin_a"].id)
    assert old.role == "teacher" and not old.active


# ---------- auth ----------
def test_login_wrong_password_and_inactive(app, world):
    c = app.test_client()
    r = c.post("/login", data={"email": "admin@a.test", "password": "nope"})
    assert r.status_code == 200 and b"match" in r.data
    world["ta"].active = False
    services.commit()
    r = c.post("/login", data={"email": "t1@a.test", "password": "password-123"})
    assert r.status_code == 200


def test_inactive_org_blocks_login(app, world):
    world["a"].active = False
    services.commit()
    r = app.test_client().post("/login", data={"email": "admin@a.test", "password": "password-123"})
    assert r.status_code == 200


def test_forced_password_change(app, world):
    u, pw = services.create_user(world["a"], "Fresh", "fresh@a.test", next_mobile())
    services.commit()
    c = app.test_client()
    c.post("/login", data={"email": "fresh@a.test", "password": pw})
    r = c.get("/classes")
    assert r.status_code == 302 and "/account/password" in r.headers["Location"]
    bad = c.post("/account/password", data={"current": pw, "new": "short", "again": "short"})
    assert b"at least 10" in bad.data
    ok = c.post("/account/password", data={"current": pw, "new": "a-new-password!", "again": "a-new-password!"})
    assert ok.status_code == 302
    assert c.get("/classes").status_code == 200


def test_login_requires_auth(app, world):
    assert app.test_client().get("/classes").status_code == 302


def test_next_param_open_redirect_blocked(app, world):
    c = app.test_client()
    r = c.post("/login?next=//evil.com", data={"email": "t1@a.test", "password": "password-123"})
    assert r.headers["Location"].endswith("/classes")


# ---------- not found is a 404, never a crash ----------
def test_missing_records_give_404(app, world):
    c = client_for(app, "admin@a.test")
    for url in ("/classes/99999", "/sessions/99999", "/classes/99999/grid", "/students/99999/deactivate",
                "/classes/99999/edit", "/no-such-page"):
        assert c.get(url).status_code == 404, url
    assert c.post(f"/sessions/{sid(world)}/resolve/99999").status_code == 404
    assert c.post(f"/sessions/{sid(world)}/reject/99999").status_code == 404


# ---------- role and tenant isolation ----------
def test_teacher_cannot_see_other_teachers_class_or_other_org(app, world):
    c = client_for(app, "t1@a.test")
    assert c.get(f"/classes/{world['ca'].id}").status_code == 200
    assert c.get(f"/classes/{world['cx'].id}").status_code == 404   # same org, other teacher
    assert c.get(f"/classes/{world['cb'].id}").status_code == 404   # other org
    assert c.get(f"/sessions/{sid(world, 'cb')}").status_code == 404
    assert c.get(f"/sessions/{sid(world, 'cx')}").status_code == 404
    assert c.post(f"/classes/{world['cb'].id}/end").status_code == 404
    assert c.get(f"/classes/{world['cb'].id}/grid").status_code == 404


def test_co_teacher_can_see_and_record(app, world):
    world["cx"].co_teacher_id = world["ta"].id
    services.commit()
    c = client_for(app, "t1@a.test")
    assert c.get(f"/classes/{world['cx'].id}").status_code == 200
    assert "Other teacher class" in c.get("/classes").data.decode()


def test_admin_sees_all_org_classes_but_not_other_orgs(app, world):
    c = client_for(app, "admin@a.test")
    assert c.get(f"/classes/{world['ca'].id}").status_code == 200
    assert c.get(f"/classes/{world['cx'].id}").status_code == 200
    assert c.get(f"/classes/{world['cb'].id}").status_code == 404
    html = c.get("/classes").data.decode()
    assert "A class" in html and "Other teacher class" in html and "B class" not in html


def test_student_isolation(app, world):
    c = client_for(app, "t1@a.test")
    assert c.get(f"/students?selected={world['sb'].id}").status_code == 200
    assert b"Bea Other" not in c.get(f"/students?selected={world['sb'].id}").data
    assert c.get(f"/students/{world['sb'].id}/deactivate").status_code == 404
    assert c.post(f"/sessions/{sid(world)}/mark", data={"student_id": world["sb"].id, "status": "present"}).status_code == 404


def test_teacher_sees_all_org_students_as_tiles(app, world):
    html = client_for(app, "t1@a.test").get("/students").data.decode()
    assert "Aoife Murphy" in html and "Cian Byrne" in html and "Bea Other" not in html
    assert 'class="tile' in html


def test_teacher_cannot_access_admin_or_platform(app, world):
    c = client_for(app, "t1@a.test")
    assert c.get("/admin/teachers").status_code == 403
    assert c.get("/platform/").status_code == 403
    assert c.post(f"/classes/{world['ca'].id}/owner", data={"teacher_id": world["ta2"].id}).status_code == 403


def test_admin_manages_only_own_teachers(app, world):
    c = client_for(app, "admin@a.test")
    assert c.get("/admin/teachers").status_code == 200
    assert c.post(f"/admin/teachers/{world['tb'].id}/toggle").status_code == 404
    assert c.post(f"/admin/teachers/{world['ta'].id}/toggle").status_code == 302
    assert db.session.get(User, world["ta"].id).active is False
    r = c.post("/admin/teachers", data={"name": "Newbie", "email": "newbie@a.test", "mobile": "+353 87 999 0001"})
    assert b"Temporary password" in r.data
    u = User.query.filter_by(email="newbie@a.test", role="teacher").one()
    assert u.mobile == "+353879990001"


def test_add_teacher_with_bad_or_used_mobile_stays_on_form(app, world):
    c = client_for(app, "admin@a.test")
    r = c.post("/admin/teachers", data={"name": "N", "email": "n@a.test", "mobile": "0871234567"})
    assert r.status_code == 200 and b"international format" in r.data
    r = c.post("/admin/teachers", data={"name": "N", "email": "n@a.test", "mobile": world["ta"].mobile})
    assert r.status_code == 200 and b"already in use" in r.data


def test_admin_reassigns_class_owner_only_within_org(app, world):
    c = client_for(app, "admin@a.test")
    assert c.post(f"/classes/{world['ca'].id}/owner", data={"teacher_id": world["tb"].id}).status_code == 404
    assert c.post(f"/classes/{world['ca'].id}/owner", data={"teacher_id": world["ta2"].id}).status_code == 302
    db.session.refresh(world["ca"])
    assert world["ca"].teacher_id == world["ta2"].id


def test_teacher_audit_scope(app, world):
    admin_c, t = client_for(app, "admin@a.test"), client_for(app, "t1@a.test")
    t.post(f"/sessions/{sid(world)}/mark", data={"student_id": world["s1"].id, "status": "present"})
    tx = client_for(app, "t2@a.test")
    assert b"attendance \xc2\xb7 create" in t.get("/audit").data
    assert b"attendance \xc2\xb7 create" not in tx.get("/audit").data  # only sees entries for own classes
    assert b"attendance \xc2\xb7 create" in admin_c.get("/audit").data


# ---------- teacher flows ----------
def test_create_weekly_class_via_form_generates_sessions(app, world):
    c = client_for(app, "t1@a.test")
    r = c.post("/classes/new", data={"name": "Sunday Art", "description": "Painting", "class_type": "weekly",
                                     "weekday": "7", "start_time": "10:00", "duration_minutes": "90",
                                     "first_date": "2026-05-05", "late_after_minutes": "10"})
    assert r.status_code == 302
    cls = Class.query.filter_by(name="Sunday Art").one()
    assert cls.first_date == date(2026, 5, 10) and cls.weekday == 7 and cls.teacher_id == world["ta"].id
    assert Session.query.filter_by(class_id=cls.id).count() >= 12


def test_create_one_off_class_via_form(app, world):
    c = client_for(app, "t1@a.test")
    r = c.post("/classes/new", data={"name": "Open day", "description": "Once only", "class_type": "one-off",
                                     "weekday": "3", "start_time": "11:00", "first_date": "2026-05-21"})
    assert r.status_code == 302
    cls = Class.query.filter_by(name="Open day").one()
    assert cls.class_type == "one-off" and cls.weekday is None and cls.end_date is None
    assert [s.date for s in cls.sessions] == [date(2026, 5, 21)]


def test_class_form_errors_stay_on_form(app, world):
    c = client_for(app, "t1@a.test")
    r = c.post("/classes/new", data={"name": "No description", "start_time": "10:00", "weekday": "1",
                                     "first_date": "2026-05-05"})
    assert r.status_code == 200 and b"description" in r.data
    r = c.post("/classes/new", data={"name": "X", "description": "Y", "weekday": "1", "start_time": "10:00",
                                     "first_date": "2026-05-04", "end_date": "2026-04-01"})
    assert r.status_code == 200 and b"last date" in r.data


def test_mark_via_web_including_excused(app, world):
    c = client_for(app, "t1@a.test")
    s = sid(world)
    c.post(f"/sessions/{s}/mark", data={"student_id": world["s1"].id, "status": "late"})
    assert b"Late" in c.get(f"/sessions/{s}").data
    c.post(f"/sessions/{s}/mark", data={"student_id": world["s1"].id, "status": "excused"})
    page = c.get(f"/sessions/{s}").data
    assert b"Excused" in page and b'value="none"' not in page  # no "clear": records are corrected, not deleted


def test_reject_via_web(app, world, freeze):
    from datetime import datetime
    freeze(datetime(2026, 5, 4, 18, 0))
    world["ca"].qr_checkin_enabled = True
    services.commit()
    s = services.get_session(sid(world))
    row = services.self_checkin(s, "Stranger", "+447700900555")
    services.commit()
    c = client_for(app, "t1@a.test")
    assert b"Needs your review" in c.get(f"/sessions/{s.id}").data
    c.post(f"/sessions/{s.id}/reject/{row.id}")
    assert services.get_attendance(row.id).status == "rejected"
    assert b"Needs your review" not in c.get(f"/sessions/{s.id}").data


def test_future_session_page_blocks_recording(app, world):
    c = client_for(app, "t1@a.test")
    s = sid(world, d=date(2026, 5, 11))
    r = c.post(f"/sessions/{s}/mark", data={"student_id": world["s1"].id, "status": "present"}, follow_redirects=True)
    assert b"future" in r.data


def test_grid_and_live_json(app, world):
    c = client_for(app, "t1@a.test")
    assert c.get(f"/classes/{world['ca'].id}/grid").status_code == 200
    assert "v" in c.get(f"/sessions/{sid(world)}/live.json").get_json()


def test_qr_page_requires_enabled(app, world, freeze):
    from datetime import datetime
    freeze(datetime(2026, 5, 4, 17, 50))
    c = client_for(app, "t1@a.test")
    assert c.get(f"/sessions/{sid(world)}/qr").status_code == 302
    world["ca"].qr_checkin_enabled = True
    services.commit()
    r = c.get(f"/sessions/{sid(world)}/qr")
    assert r.status_code == 200 and b"<svg" in r.data
    assert services.get_session(sid(world)).qr_token


def test_csv_import_flow_via_web(app, world):
    c = client_for(app, "t1@a.test")
    row = "Zed One,zed@x.test,+353875550199,Ireland\n"
    r = c.post(f"/classes/{world['ca'].id}/import", data={"csv": row})
    assert b"New student" in r.data
    c.post(f"/classes/{world['ca'].id}/import", data={"confirm": "1", "csv": row})
    assert Student.query.filter_by(email="zed@x.test", organisation_id=world["a"].id).count() == 1


def test_student_make_inactive_and_reactivate(app, world):
    c = client_for(app, "t1@a.test")
    assert b"Make" in c.get(f"/students/{world['s1'].id}/deactivate").data
    c.post(f"/students/{world['s1'].id}/deactivate")
    st = db.session.get(Student, world["s1"].id)
    assert st is not None and st.active is False  # kept, never deleted
    c.post(f"/students/{world['s1'].id}/reactivate")
    assert db.session.get(Student, world["s1"].id).active is True


def test_add_student_errors_stay_on_form(app, world):
    c = client_for(app, "t1@a.test")
    r = c.post("/students", data={"name": "Zed", "email": "zed@x.test", "mobile": "12345", "nationality": "1"})
    assert r.status_code == 200 and b"international format" in r.data
    r = c.post("/students", data={"name": "Zed", "email": "zed@x.test", "mobile": world["s1"].mobile, "nationality": "1"})
    assert r.status_code == 200 and b"already registered" in r.data


def test_event_organisation_sees_its_own_labels(app, world):
    org, _ = make_org("Hope NGO", admin_email="admin@hope.test", label_set="event")
    html = client_for(app, "admin@hope.test").get("/classes").data.decode()
    assert "Events" in html and "Attendees" in html and "Organisers" in html
    assert ">Classes<" not in html


def test_security_headers(app, world):
    r = app.test_client().get("/login")
    assert "default-src 'self'" in r.headers["Content-Security-Policy"]
    assert r.headers["X-Content-Type-Options"] == "nosniff"


def test_no_inline_styles_or_scripts_in_rendered_pages(app, world):
    c = client_for(app, "t1@a.test")
    for url in ("/classes", f"/classes/{world['ca'].id}", f"/sessions/{sid(world)}", "/students",
                f"/students?selected={world['s1'].id}", f"/classes/{world['ca'].id}/grid", "/audit", "/classes/new",
                f"/classes/{world['ca'].id}/edit"):
        r = c.get(url)
        assert r.status_code == 200, url
        html = r.data.decode()
        assert ' style="' not in html and "<script>" not in html, url
        assert 'name="csrf_token"' in html or "<form" not in html, url


# ---------- platform owner ----------
@pytest.fixture()
def owner(app, world):
    p = PlatformOwner(id=1, name="Owner", email="owner@amplio.test", must_change_password=False)
    p.set_password("owner-password-1")
    db.session.add(p)
    services.commit()
    c = app.test_client()
    assert c.post("/platform/login", data={"email": "owner@amplio.test", "password": "owner-password-1"}).status_code == 302
    return c


def test_only_one_platform_owner(owner):
    db.session.add(PlatformOwner(id=2, name="Two", email="two@x.test", password_hash="x", must_change_password=False))
    with pytest.raises(services.ServiceError):
        services.commit()


def test_platform_login_separate_from_user_login(app, world, owner):
    c = app.test_client()
    r = c.post("/login", data={"email": "owner@amplio.test", "password": "owner-password-1"})
    assert r.status_code == 200  # platform owners can't use the organisation login
    assert app.test_client().post("/platform/login", data={"email": "admin@a.test", "password": "password-123"}).status_code == 200


def test_platform_owner_cannot_see_student_data(owner, world):
    assert owner.get("/classes").status_code == 403
    assert owner.get("/students").status_code == 403
    html = owner.get("/platform/").data.decode()
    assert "Org A" in html and "Aoife" not in html


NEW_ORG = {"name": "New School", "time_zone": "Europe/Dublin", "privacy_contact_email": "p@n.test",
           "label_set": "event", "admin_name": "Ada", "admin_email": "ada@n.test", "admin_mobile": "+353871110000"}


def test_platform_create_edit_org(owner, world):
    assert owner.get("/platform/orgs/new").status_code == 200
    r = owner.post("/platform/orgs/new", data=NEW_ORG)
    assert b"Temporary password" in r.data
    org = Organisation.query.filter_by(name="New School").one()
    assert org.class_label == "Event" and org.student_label_plural == "Attendees" and org.time_zone == "Europe/Dublin"
    assert User.query.filter_by(organisation_id=org.id, role="admin").count() == 1
    assert owner.get(f"/platform/orgs/{org.id}").status_code == 200
    labels = {"class_label": "Course", "teacher_label": "Tutor", "student_label": "Learner",
              "class_label_plural": "Courses", "teacher_label_plural": "Tutors", "student_label_plural": "Learners"}
    r = owner.post(f"/platform/orgs/{org.id}", data={"name": "Renamed", "time_zone": "Europe/London",
                                                    "privacy_contact_email": "privacy@n.test", "admin_name": "Ada L",
                                                    "admin_email": "ada2@n.test", "admin_mobile": "+353871110000",
                                                    "active": "", **labels})
    assert r.status_code == 302
    db.session.refresh(org)
    assert org.name == "Renamed" and org.time_zone == "Europe/London" and org.active is False
    assert org.class_label == "Course" and org.student_label_plural == "Learners"
    assert User.query.filter_by(organisation_id=org.id, role="admin").one().email == "ada2@n.test"


def test_platform_rejects_bad_input_with_friendly_messages(owner, world):
    bad = lambda **kw: owner.post("/platform/orgs/new", data={**NEW_ORG, **kw})  # noqa: E731
    assert b"valid time zone" in bad(time_zone="Mars/Base").data
    assert b"already in use" in bad(admin_email="admin@a.test").data
    assert b"already exists" in bad(name="ORG A").data  # names ignore upper and lower case
    assert b"privacy contact email" in bad(privacy_contact_email="").data
    assert b"international format" in bad(admin_mobile="087").data
    assert Organisation.query.filter_by(name="New School").count() == 0


def test_platform_reset_and_replace_admin(owner, world):
    r = owner.post(f"/platform/orgs/{world['a'].id}/reset-admin")
    assert b"Temporary password" in r.data
    r = owner.post(f"/platform/orgs/{world['a'].id}/replace-admin",
                   data={"admin_name": "Rep", "admin_email": "rep@a.test", "admin_mobile": "+353871119999"})
    assert b"Admin replaced" in r.data
    assert User.query.filter_by(organisation_id=world["a"].id, role="admin", active=True).count() == 1
    assert owner.get("/platform/orgs/99999").status_code == 404
