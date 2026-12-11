import sqlite3

import pytest

from app import create_app, services
from app.config import Config
from app.extensions import db
from app.models import Organisation
from conftest import config_for, make_org


def test_csrf_enforced_when_enabled(db_path):
    app = create_app(config_for(db_path, WTF_CSRF_ENABLED=True))
    with app.app_context():
        r = app.test_client().post("/login", data={"email": "a@b.co", "password": "x"})
        assert r.status_code == 400
        page = app.test_client().get("/login")
        assert b'name="csrf_token"' in page.data


def test_login_rate_limited(db_path):
    app = create_app(config_for(db_path, RATELIMIT_ENABLED=True, LOGIN_RATE="3 per minute"))
    with app.app_context():
        c = app.test_client()
        codes = [c.post("/login", data={"email": "a@b.co", "password": "x"}).status_code for _ in range(5)]
        assert codes[:3] == [200, 200, 200] and 429 in codes[3:]


def test_session_cookie_flags(db_path):
    class Prod(Config):
        DATABASE_PATH = str(db_path)
        SQLALCHEMY_DATABASE_URI = "sqlite:///" + DATABASE_PATH
        SECRET_KEY = "k"
        SESSION_COOKIE_SECURE = True
        WTF_CSRF_ENABLED = False
        RATELIMIT_ENABLED = False
    app = create_app(Prod)
    with app.app_context():
        make_org()
        r = app.test_client().post("/login", data={"email": "admin@a.test", "password": "password-123"},
                                   base_url="https://localhost")
        cookie = r.headers["Set-Cookie"]
        assert "HttpOnly" in cookie and "SameSite=Lax" in cookie and "Secure" in cookie
        assert "Strict-Transport-Security" in r.headers
        db.session.remove()
        db.engine.dispose()


def test_every_connection_turns_foreign_keys_on(app):
    assert db.session.execute(db.text("PRAGMA foreign_keys")).scalar() == 1


def test_schema_files_build_the_rules(schema_db):
    """The database built from schema/ has the triggers and indexes the app relies on."""
    con = sqlite3.connect(schema_db)
    triggers = {r[0] for r in con.execute("select name from sqlite_master where type='trigger'")}
    assert any("session" in t for t in triggers)
    indexes = {r[0] for r in con.execute("select name from sqlite_master where type='index'")}
    assert any("admin" in i for i in indexes)
    assert con.execute("pragma journal_mode").fetchone()[0].lower() in ("wal", "delete")
    con.close()


def test_one_active_admin_rule_is_in_the_database(schema_db, tmp_path):
    """Checked with plain sqlite3, outside the app, so the rule is proven to live in the database."""
    import shutil
    path = tmp_path / "raw.db"
    shutil.copy(schema_db, path)
    con = sqlite3.connect(path)
    con.execute("PRAGMA foreign_keys = ON")
    tz = con.execute("select id from time_zone where name = 'Europe/Dublin'").fetchone()[0]
    con.execute("insert into organisation(name, time_zone_id, privacy_contact_email, class_label, teacher_label, "
                "student_label, class_label_plural, teacher_label_plural, student_label_plural, created_at) "
                "values ('O', :tz, 'p@o.test', 'Class', 'Teacher', 'Student', 'Classes', 'Teachers', 'Students', "
                "'2026-01-01')", {"tz": tz})
    org = con.execute("select id from organisation").fetchone()[0]
    ins = ("insert into user(organisation_id, name, email, password_hash, role, active, must_change_password, "
           "mobile, created_at) values (:org, 'N', :email, 'h', 'admin', 1, 1, :mobile, '2026-01-01')")
    # The values sit in their own variables, not inside execute(): tools/check_db.py reads the "+"
    # of a mobile number written inside execute() as SQL glued together with +.
    first_admin = {"org": org, "email": "a@x.test", "mobile": "+353871000001"}
    second_admin = {"org": org, "email": "b@x.test", "mobile": "+353871000002"}
    con.execute(ins, first_admin)
    with pytest.raises(sqlite3.IntegrityError):
        con.execute(ins, second_admin)
    con.close()


def test_database_rejects_a_value_its_check_rule_forbids(world):
    world["ca"].duration_minutes = 0
    with pytest.raises(services.ServiceError):
        services.commit()


def test_database_rejects_a_missing_required_field(world):
    world["ca"].description = None
    with pytest.raises(services.ServiceError):
        services.commit()


def test_restrict_blocks_deleting_an_organisation_that_has_records(world):
    """The app offers no delete; the database's RESTRICT rule also blocks it while records point to it."""
    from sqlalchemy.exc import IntegrityError
    with pytest.raises(IntegrityError):
        db.session.execute(db.text("DELETE FROM organisation WHERE id = :id"), {"id": world["a"].id})
    db.session.rollback()
    assert services.get_organisation(world["a"].id) is not None


def test_data_survives_closing_and_reopening_the_database(db_path):
    app = create_app(config_for(db_path))
    with app.app_context():
        make_org("Lasting School", admin_email="admin@lasting.test")
        db.session.remove()
        db.engine.dispose()
    reopened = create_app(config_for(db_path))
    with reopened.app_context():
        org = Organisation.query.filter_by(name="Lasting School").one()
        assert services.get_active_admin(org.id).email == "admin@lasting.test"
        db.session.remove()
        db.engine.dispose()


def test_cli_create_organisation_and_top_up(app):
    runner = app.test_cli_runner()
    r = runner.invoke(args=["create-organisation", "--name", "CLI School", "--admin-name", "Ad",
                            "--admin-email", "ad@cli.test", "--admin-mobile", "+353871234500",
                            "--privacy-email", "privacy@cli.test", "--labels", "event"])
    assert "Temporary password:" in r.output, r.output
    org = Organisation.query.filter_by(name="CLI School").one()
    assert org.class_label == "Event"
    r = runner.invoke(args=["top-up-sessions"])
    assert "Created" in r.output
    r = runner.invoke(args=["init-platform-owner", "--name", "Own", "--email", "own@x.test",
                            "--password", "long-enough-pass"])
    assert "created" in r.output
