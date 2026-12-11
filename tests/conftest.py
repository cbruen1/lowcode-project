"""Shared test setup. Every test gets its own temporary database built from the real
schema/*.sql files (the same way tools/migrate.py builds app.db), never app.db itself."""
import os
import shutil
import sys
from datetime import date, datetime, time

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
from migrate import migrate  # noqa: E402

from app import create_app, services, timeutil  # noqa: E402
from app.config import TestConfig  # noqa: E402
from app.extensions import db  # noqa: E402

SCHEMA_DIR = os.path.join(ROOT, "schema")


@pytest.fixture(scope="session")
def schema_db(tmp_path_factory):
    """One database built from schema/ for the whole test run; each test copies it."""
    path = tmp_path_factory.mktemp("schema") / "template.db"
    migrate(str(path), SCHEMA_DIR, quiet=True)
    return path


@pytest.fixture()
def db_path(schema_db, tmp_path):
    path = tmp_path / "test.db"
    shutil.copy(schema_db, path)
    return path


def config_for(path, **over):
    """A test config class that uses the database file at `path`."""
    return type("Cfg", (TestConfig,), {"SQLALCHEMY_DATABASE_URI": "sqlite:///" + str(path),
                                       "DATABASE_PATH": str(path), **over})


@pytest.fixture()
def app(db_path):
    app = create_app(config_for(db_path))

    @app.before_request
    def _isolate_login_between_clients():
        # The fixture keeps one app context open, so g would leak the cached login across test clients.
        from flask import g
        g.pop("_login_user", None)

    with app.app_context():
        yield app
        db.session.remove()
        db.engine.dispose()


@pytest.fixture()
def freeze(monkeypatch):
    def _freeze(dt: datetime):
        monkeypatch.setattr(timeutil, "now_utc", lambda: dt)
        monkeypatch.setattr(services, "now_utc", lambda: dt)
    return _freeze


_mobile_counter = iter(range(1000000, 9999999))


def next_mobile():
    """A new, valid, unique E.164 mobile number for test data."""
    return f"+35387{next(_mobile_counter)}"


def country_id(code="IE"):
    return services.find_country(code).id


def make_org(name="Org A", tz="Europe/Dublin", admin_email="admin@a.test", label_set="class"):
    org, admin, _ = services.create_organisation(name, tz, "privacy@" + admin_email.split("@")[1],
                                                 "Admin " + name, admin_email, next_mobile(), label_set)
    admin.set_password("password-123")
    admin.must_change_password = False
    services.commit()
    return org, admin


def make_teacher(org, email, name="Teacher"):
    u, _ = services.create_user(org, name, email, next_mobile())
    u.set_password("password-123")
    u.must_change_password = False
    services.commit()
    return u


def make_class(org, teacher, name="Maths", weekday=1, start=time(19, 0), first=None, **kw):
    """A weekly class (weekday 1 = Monday). first must fall on the weekday."""
    first = first or date(2026, 1, 5)
    data = dict(name=name, description=name + " description", class_type="weekly", weekday=weekday,
                start_time=start, first_date=first, end_date=None)
    data.update(kw)
    return services.create_class(org, teacher, data, teacher)


def make_student(org, name, email, mobile=None, code="IE"):
    st, _ = services.create_student(org.id, name, email, mobile or next_mobile(), country_id(code))
    return st


def login(client, email, password="password-123", path="/login"):
    return client.post(path, data={"email": email, "password": password}, follow_redirects=False)


@pytest.fixture()
def world(app, freeze):
    """Two orgs, each with admin and a teacher with a class and students."""
    freeze(datetime(2026, 5, 4, 12, 0))  # a Monday
    a, admin_a = make_org("Org A", admin_email="admin@a.test")
    b, admin_b = make_org("Org B", admin_email="admin@b.test")
    ta, ta2 = make_teacher(a, "t1@a.test"), make_teacher(a, "t2@a.test")
    tb = make_teacher(b, "t@b.test")
    ca = make_class(a, ta, "A class", first=date(2026, 4, 6))
    cb = make_class(b, tb, "B class", first=date(2026, 4, 6))
    cx = make_class(a, ta2, "Other teacher class", first=date(2026, 4, 6))
    s1 = make_student(a, "Aoife Murphy", "aoife@x.test", "+353861111111")
    s2 = make_student(a, "Cian Byrne", "cian@x.test", "+353862222222")
    sb = make_student(b, "Bea Other", "bea@x.test", "+353863333333")
    services.enrol(ca, s1)
    services.enrol(ca, s2)
    services.commit()
    return dict(a=a, b=b, admin_a=admin_a, admin_b=admin_b, ta=ta, ta2=ta2, tb=tb, ca=ca, cb=cb, cx=cx,
                s1=s1, s2=s2, sb=sb)


@pytest.fixture(autouse=True)
def fast_hashing(monkeypatch):
    from argon2 import PasswordHasher
    from app import models
    monkeypatch.setattr(models, "_ph", PasswordHasher(time_cost=1, memory_cost=8, parallelism=1))
