"""SQLAlchemy model classes. They only READ and WRITE the tables: the tables themselves
are built by the numbered SQL files in schema/ (python tools/migrate.py app.db).
Each class below must match its table in schema/ exactly."""
import secrets
from datetime import timedelta

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError
from flask_login import UserMixin
from sqlalchemy.dialects.sqlite import DATETIME, TIME

from . import timeutil
from .extensions import db, login_manager

_ph = PasswordHasher()

# The database checks that dates and times are written in exact text forms
# (see docs/data-model.md). These types make SQLAlchemy write them that way.
#   Date            -> 'YYYY-MM-DD'          (SQLAlchemy's normal Date already does this)
#   DateTimeMinute  -> 'YYYY-MM-DD HH:MM'    (session.starts_at, attendance.recorded_at)
#   DateTimeSecond  -> 'YYYY-MM-DD HH:MM:SS' (audit_log.timestamp)
#   TimeMinute      -> 'HH:MM'               (class.start_time)
DateTimeMinute = DATETIME(storage_format="%(year)04d-%(month)02d-%(day)02d %(hour)02d:%(minute)02d",
                          regexp=r"(\d+)-(\d+)-(\d+) (\d+):(\d+)")
DateTimeSecond = DATETIME(
    storage_format="%(year)04d-%(month)02d-%(day)02d %(hour)02d:%(minute)02d:%(second)02d",
    regexp=r"(\d+)-(\d+)-(\d+) (\d+):(\d+):(\d+)")
TimeMinute = TIME(storage_format="%(hour)02d:%(minute)02d", regexp=r"(\d+):(\d+)")


def _now():
    return timeutil.now_utc()


def _today():
    return timeutil.now_utc().date()


class PasswordMixin:
    def set_password(self, pw: str):
        self.password_hash = _ph.hash(pw)

    def check_password(self, pw: str) -> bool:
        try:
            return _ph.verify(self.password_hash, pw)
        except (VerifyMismatchError, InvalidHashError):
            return False


def new_temp_password() -> str:
    alphabet = "abcdefghjkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    return "".join(secrets.choice(alphabet) for _ in range(12))


# The two ready-made label sets (docs/data-model.md, organisation).
LABEL_SETS = {
    "class": dict(class_label="Class", teacher_label="Teacher", student_label="Student",
                  class_label_plural="Classes", teacher_label_plural="Teachers",
                  student_label_plural="Students"),
    "event": dict(class_label="Event", teacher_label="Organiser", student_label="Attendee",
                  class_label_plural="Events", teacher_label_plural="Organisers",
                  student_label_plural="Attendees"),
}
LABEL_FIELDS = tuple(LABEL_SETS["class"])


class TimeZone(db.Model):
    __tablename__ = "time_zone"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.Text, nullable=False, unique=True)


class Country(db.Model):
    __tablename__ = "country"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.Text, nullable=False, unique=True)
    code = db.Column(db.Text, nullable=False, unique=True)


class Organisation(db.Model):
    __tablename__ = "organisation"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.Text, nullable=False)
    time_zone_id = db.Column(db.Integer, db.ForeignKey("time_zone.id"), nullable=False)
    privacy_contact_email = db.Column(db.Text, nullable=False)
    active = db.Column(db.Boolean, nullable=False, default=True)
    class_label = db.Column(db.Text, nullable=False)
    teacher_label = db.Column(db.Text, nullable=False)
    student_label = db.Column(db.Text, nullable=False)
    class_label_plural = db.Column(db.Text, nullable=False)
    teacher_label_plural = db.Column(db.Text, nullable=False)
    student_label_plural = db.Column(db.Text, nullable=False)
    created_at = db.Column(db.Date, nullable=False, default=_today)

    time_zone_row = db.relationship("TimeZone")
    users = db.relationship("User", backref="organisation", lazy="dynamic")

    @property
    def time_zone(self) -> str:
        """The official time zone name, e.g. Europe/Dublin."""
        return self.time_zone_row.name


class User(UserMixin, PasswordMixin, db.Model):
    __tablename__ = "user"
    id = db.Column(db.Integer, primary_key=True)
    organisation_id = db.Column(db.Integer, db.ForeignKey("organisation.id"), nullable=False)
    name = db.Column(db.Text, nullable=False)
    email = db.Column(db.Text, nullable=False, unique=True)
    password_hash = db.Column(db.Text, nullable=False)
    role = db.Column(db.Text, nullable=False)  # admin | teacher
    active = db.Column(db.Boolean, nullable=False, default=True)
    must_change_password = db.Column(db.Boolean, nullable=False, default=True)
    mobile = db.Column(db.Text, nullable=False, unique=True)
    created_at = db.Column(db.Date, nullable=False, default=_today)

    kind = "user"

    def get_id(self):
        return f"u:{self.id}"

    @property
    def is_admin(self):
        return self.role == "admin"

    @property
    def is_active(self):
        return self.active and self.organisation.active


class PlatformOwner(UserMixin, PasswordMixin, db.Model):
    __tablename__ = "platform_owner"
    id = db.Column(db.Integer, primary_key=True)  # always 1: only one owner
    name = db.Column(db.Text, nullable=False)
    email = db.Column(db.Text, nullable=False, unique=True)
    password_hash = db.Column(db.Text, nullable=False)
    must_change_password = db.Column(db.Boolean, nullable=False, default=False)

    kind = "platform"
    is_admin = False

    def get_id(self):
        return f"p:{self.id}"


@login_manager.user_loader
def load_user(uid):
    try:
        kind, _, raw = uid.partition(":")
        ident = int(raw)
    except ValueError:
        return None
    if kind == "u":
        return db.session.get(User, ident)
    if kind == "p":
        return db.session.get(PlatformOwner, ident)
    return None


class Student(db.Model):
    __tablename__ = "student"
    id = db.Column(db.Integer, primary_key=True)
    organisation_id = db.Column(db.Integer, db.ForeignKey("organisation.id"), nullable=False)
    name = db.Column(db.Text, nullable=False)
    mobile = db.Column(db.Text, nullable=False)
    email = db.Column(db.Text, nullable=False)
    nationality = db.Column(db.Integer, db.ForeignKey("country.id"), nullable=False)  # a country id
    active = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.Date, nullable=False, default=_today)

    country = db.relationship("Country")


class Class(db.Model):
    __tablename__ = "class"
    id = db.Column(db.Integer, primary_key=True)
    organisation_id = db.Column(db.Integer, db.ForeignKey("organisation.id"), nullable=False)
    teacher_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    co_teacher_id = db.Column(db.Integer, db.ForeignKey("user.id"))
    name = db.Column(db.Text, nullable=False)
    description = db.Column(db.Text, nullable=False)
    class_type = db.Column(db.Text, nullable=False)  # one-off | weekly
    weekday = db.Column(db.Integer)  # 1 = Monday ... 7 = Sunday; empty for one-off
    start_time = db.Column(TimeMinute, nullable=False)  # local time
    duration_minutes = db.Column(db.Integer, nullable=False, default=120)
    first_date = db.Column(db.Date, nullable=False)
    end_date = db.Column(db.Date)
    late_after_minutes = db.Column(db.Integer, nullable=False, default=15)
    qr_checkin_enabled = db.Column(db.Boolean, nullable=False, default=False)
    checkin_opens_before_minutes = db.Column(db.Integer, nullable=False, default=15)
    checkin_closes_after_minutes = db.Column(db.Integer, nullable=False, default=30)
    active = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.Date, nullable=False, default=_today)

    organisation = db.relationship("Organisation")
    teacher = db.relationship("User", foreign_keys=[teacher_id])
    co_teacher = db.relationship("User", foreign_keys=[co_teacher_id])
    enrolments = db.relationship("Enrolment", backref="class_")
    sessions = db.relationship("Session", backref="class_", order_by="Session.date")

    @property
    def is_weekly(self):
        return self.class_type == "weekly"

    @property
    def py_weekday(self):
        """Python's weekday numbering (Monday = 0), or None for a one-off class."""
        return self.weekday - 1 if self.weekday else None

    @property
    def current_enrolments(self):
        """Enrolments that have not ended (the students in the class now)."""
        return [e for e in self.enrolments if e.end_date is None]


class Enrolment(db.Model):
    __tablename__ = "enrolment"
    id = db.Column(db.Integer, primary_key=True)
    organisation_id = db.Column(db.Integer, db.ForeignKey("organisation.id"), nullable=False)
    class_id = db.Column(db.Integer, db.ForeignKey("class.id"), nullable=False)
    student_id = db.Column(db.Integer, db.ForeignKey("student.id"), nullable=False)
    start_date = db.Column(db.Date, nullable=False)
    end_date = db.Column(db.Date)  # empty = still enrolled

    student = db.relationship("Student")


class Session(db.Model):
    __tablename__ = "session"
    id = db.Column(db.Integer, primary_key=True)
    organisation_id = db.Column(db.Integer, db.ForeignKey("organisation.id"), nullable=False)
    class_id = db.Column(db.Integer, db.ForeignKey("class.id"), nullable=False)
    date = db.Column(db.Date, nullable=False)  # local date
    starts_at = db.Column(DateTimeMinute, nullable=False)  # UTC
    status = db.Column(db.Text, nullable=False, default="scheduled")  # scheduled | cancelled
    qr_token = db.Column(db.Text, unique=True)  # only for classes with QR check-in

    attendance = db.relationship("Attendance", backref="session")

    @property
    def ends_at(self):
        return self.starts_at + timedelta(minutes=self.class_.duration_minutes)

    def local_start(self):
        return timeutil.utc_to_local(self.starts_at, self.class_.organisation.time_zone)


class Attendance(db.Model):
    __tablename__ = "attendance"
    id = db.Column(db.Integer, primary_key=True)
    organisation_id = db.Column(db.Integer, db.ForeignKey("organisation.id"), nullable=False)
    session_id = db.Column(db.Integer, db.ForeignKey("session.id"), nullable=False)
    student_id = db.Column(db.Integer, db.ForeignKey("student.id"))
    submitted_name = db.Column(db.Text)
    submitted_mobile = db.Column(db.Text)
    status = db.Column(db.Text, nullable=False)  # present | late | absent | excused | rejected
    source = db.Column(db.Text, nullable=False)  # teacher | self
    enrolled = db.Column(db.Boolean, nullable=False)
    recorded_by_user_id = db.Column(db.Integer, db.ForeignKey("user.id"))
    recorded_at = db.Column(DateTimeMinute, nullable=False, default=_now)  # UTC

    student = db.relationship("Student")


class AuditLog(db.Model):
    """Holds no personal data: only ids, action names and status changes. Never deleted."""
    __tablename__ = "audit_log"
    id = db.Column(db.Integer, primary_key=True)
    organisation_id = db.Column(db.Integer, db.ForeignKey("organisation.id"), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"))
    platform_owner_id = db.Column(db.Integer, db.ForeignKey("platform_owner.id"))
    action = db.Column(db.Text, nullable=False)
    class_id = db.Column(db.Integer, db.ForeignKey("class.id"))
    session_id = db.Column(db.Integer, db.ForeignKey("session.id"))
    attendance_id = db.Column(db.Integer, db.ForeignKey("attendance.id"))
    student_id = db.Column(db.Integer, db.ForeignKey("student.id"))
    before = db.Column(db.Text)
    after = db.Column(db.Text)
    timestamp = db.Column(DateTimeSecond, nullable=False, default=_now)  # UTC

    user = db.relationship("User")
