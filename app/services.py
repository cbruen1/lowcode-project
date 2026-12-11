"""All reading and writing of app data goes through the functions in this file.

* Read functions (get_...) return None when something is not found; the route then shows a 404 page.
* Nothing is ever deleted (docs/data-model.md): records are marked inactive, ended, cancelled,
  rejected or corrected instead.
* When the database rejects data (an IntegrityError), commit() turns it into a ServiceError with
  a friendly message, which the route shows on the form.
"""
import csv
import io
import json
import re
import secrets
from datetime import timedelta
from types import SimpleNamespace

from sqlalchemy import func, or_
from sqlalchemy.exc import IntegrityError

from .extensions import db
from .models import (LABEL_FIELDS, LABEL_SETS, Attendance, AuditLog, Class, Country, Enrolment,
                     Organisation, Session, Student, TimeZone, User, new_temp_password)
from .timeutil import local_to_utc, now_utc, occurrence_dates, today_local

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
MOBILE_RE = re.compile(r"^\+[1-9][0-9]{6,14}$")  # E.164: + then 7 to 15 digits, first digit not 0
STATUSES = ("present", "late", "absent", "excused")  # what a teacher can record
COMMON_TIME_ZONES = ["Europe/Dublin", "Europe/London", "Europe/Paris", "Europe/Berlin", "America/New_York"]


class ServiceError(Exception):
    pass


# ---------- checking input ----------
def norm_email(e: str) -> str:
    return (e or "").strip().lower()


def valid_email(e: str) -> bool:
    return bool(EMAIL_RE.match(e or "")) and len(e) <= 255


def norm_mobile(m: str) -> str:
    """Remove spaces, hyphens, dots and brackets; a leading 00 becomes +."""
    m = re.sub(r"[\s\-().]", "", m or "")
    if m.startswith("00"):
        m = "+" + m[2:]
    return m


def valid_mobile(m: str) -> bool:
    return bool(MOBILE_RE.match(m or ""))


MOBILE_HELP = "Enter the mobile number in international format, starting with + and the country code, e.g. +353871234567."


def _to_int(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


# ---------- saving, with friendly messages when the database says no ----------
_FRIENDLY = [
    ("organisation.name", "An organisation with that name already exists."),
    ("user.email", "That email is already in use."),
    ("user.mobile", "That mobile number is already in use."),
    ("user.organisation_id", "This organisation already has an active admin."),
    ("student.organisation_id, student.email", "A student with that email is already registered."),
    ("student.organisation_id, student.mobile", "A student with that mobile number is already registered."),
    ("enrolment.class_id, enrolment.student_id", "That student is already in this class."),
    ("session.class_id, session.date", "There is already a session on that date."),
    ("attendance.session_id, attendance.submitted_mobile", "That mobile number has already checked in for this session."),
    ("attendance.session_id, attendance.student_id", "That student already has attendance for this session."),
    ("FOREIGN KEY constraint failed", "That links to something that doesn't exist or belongs to another organisation."),
]
_TRIGGER_MESSAGES = ("Session date is", "A one-off class can only")


def friendly_error(error: IntegrityError) -> str:
    text = str(error.orig)
    for message in _TRIGGER_MESSAGES:
        if message in text:
            return text.split(" (")[0] + "."  # the trigger's own message is already plain English
    for key, message in _FRIENDLY:
        if key in text:
            return message
    return "Some of the details aren't valid. Please check them and try again."


def commit():
    """Save all changes. If the database rejects them, undo and raise ServiceError."""
    try:
        db.session.commit()
    except IntegrityError as e:
        db.session.rollback()
        raise ServiceError(friendly_error(e)) from e


def _flush():
    """Send changes to the database now (to get new ids), with the same friendly errors."""
    try:
        db.session.flush()
    except IntegrityError as e:
        db.session.rollback()
        raise ServiceError(friendly_error(e)) from e


# ---------- reading and listing (None means not found) ----------
def get_organisation(org_id):
    return db.session.get(Organisation, org_id)


def get_user(user_id, org_id=None):
    u = db.session.get(User, user_id)
    return u if u is not None and (org_id is None or u.organisation_id == org_id) else None


def get_student(student_id, org_id=None):
    st = db.session.get(Student, student_id)
    return st if st is not None and (org_id is None or st.organisation_id == org_id) else None


def get_class(class_id):
    return db.session.get(Class, class_id)


def get_session(session_id):
    return db.session.get(Session, session_id)


def get_session_by_token(token):
    return Session.query.filter_by(qr_token=token).first() if token else None


def get_attendance(att_id, session_id=None):
    a = db.session.get(Attendance, att_id)
    return a if a is not None and (session_id is None or a.session_id == session_id) else None


def get_active_admin(org_id):
    return User.query.filter_by(organisation_id=org_id, role="admin", active=True).first()


def list_organisations():
    return Organisation.query.order_by(func.lower(Organisation.name)).all()


def list_users(org_id, role=None, active_only=False):
    q = User.query.filter_by(organisation_id=org_id)
    if role:
        q = q.filter_by(role=role)
    if active_only:
        q = q.filter_by(active=True)
    return q.order_by(User.active.desc(), func.lower(User.name)).all()


def list_students(org_id, search="", active_only=False):
    q = Student.query.filter_by(organisation_id=org_id)
    if active_only:
        q = q.filter_by(active=True)
    if search:
        like = f"%{search.lower()}%"
        q = q.filter(or_(func.lower(Student.name).like(like), Student.email.like(like), Student.mobile.like(like)))
    return q.order_by(Student.active.desc(), func.lower(Student.name)).all()


def list_classes(user):
    """Classes the user may see: an admin sees all in the organisation, a teacher sees
    the classes they teach or co-teach."""
    q = Class.query.filter_by(organisation_id=user.organisation_id)
    if not user.is_admin:
        q = q.filter(or_(Class.teacher_id == user.id, Class.co_teacher_id == user.id))
    return q.order_by(func.lower(Class.name)).all()


def can_see_class(user, cls) -> bool:
    return (cls.organisation_id == user.organisation_id
            and (user.is_admin or user.id in (cls.teacher_id, cls.co_teacher_id)))


def list_countries():
    """Countries by name, with 'Unlisted' (code ZZ) last."""
    return Country.query.order_by(Country.code == "ZZ", Country.name).all()


def find_country(text):
    """A country by its two-letter code or its name (not case sensitive), or None."""
    t = (text or "").strip()
    if not t:
        return None
    if len(t) == 2:
        found = Country.query.filter_by(code=t.upper()).first()
        if found:
            return found
    return Country.query.filter(func.lower(Country.name) == t.lower()).first()


def list_time_zone_names():
    names = [n for (n,) in db.session.query(TimeZone.name).order_by(TimeZone.name)]
    return [n for n in COMMON_TIME_ZONES if n in names] + [n for n in names if n not in COMMON_TIME_ZONES]


def find_time_zone(name):
    return TimeZone.query.filter_by(name=name).first() if name else None


def labels_for(org):
    """The organisation's own words for class / teacher / student (defaults if no organisation)."""
    src = org if org is not None else SimpleNamespace(**LABEL_SETS["class"])
    return SimpleNamespace(Class=src.class_label, Classes=src.class_label_plural,
                           Teacher=src.teacher_label, Teachers=src.teacher_label_plural,
                           Student=src.student_label, Students=src.student_label_plural)


# ---------- audit ----------
def audit(org_id, action, actor=None, class_id=None, session_id=None, attendance_id=None,
          before=None, after=None, student_id=None):
    """Audit rows carry ids and status words only, never names, emails or mobiles."""
    entry = AuditLog(organisation_id=org_id, action=action, class_id=class_id,
                     session_id=session_id, attendance_id=attendance_id, student_id=student_id,
                     before=json.dumps(before) if before is not None else None,
                     after=json.dumps(after) if after is not None else None,
                     timestamp=now_utc())
    if actor is not None:
        if actor.kind == "user":
            entry.user_id = actor.id
        else:
            entry.platform_owner_id = actor.id
    db.session.add(entry)
    return entry


# ---------- classes ----------
def create_class(org, teacher, data, actor):
    """data: name, description, class_type, weekday (1-7 or None), start_time, first_date, end_date,
    co_teacher_id and the minute settings. The database checks the dates fit together."""
    c = Class(organisation_id=org.id, teacher_id=teacher.id, active=True, **data)
    db.session.add(c)
    _flush()
    ensure_sessions(c)
    audit(org.id, "class.create", actor, class_id=c.id)
    return c


def update_class(cls, data, new_end_date, actor):
    """Change a class's details. The schedule (type, weekday, first date) is fixed once the
    class exists; the last date, start time and length can change."""
    if cls.is_weekly and new_end_date != cls.end_date:
        _change_end_date(cls, new_end_date)
    old_start = cls.start_time
    for k, v in data.items():
        setattr(cls, k, v)
    if cls.co_teacher_id == cls.teacher_id:
        cls.co_teacher_id = None
    _flush()
    if cls.start_time != old_start:
        reschedule_future(cls)
    ensure_sessions(cls)
    audit(cls.organisation_id, "class.update", actor, class_id=cls.id)


def _change_end_date(cls, new_end):
    if new_end is not None and new_end < cls.first_date:
        raise ServiceError("The last date can't be before the first date.")
    if new_end is not None:
        later = Session.query.filter(Session.class_id == cls.id, Session.date > new_end).all()
        if any(s.attendance for s in later):
            raise ServiceError("Attendance is already recorded after that date, so the class can't end before it.")
        for s in later:
            s.status = "cancelled"  # sessions are kept, never deleted
        _flush()  # cancel them BEFORE the class's end date moves (the session trigger checks dates)
    cls.end_date = new_end


def set_class_teacher(cls, user, actor):
    """Change who owns (teaches) a class. A co-teacher who becomes the teacher is no longer co-teacher."""
    if user.organisation_id != cls.organisation_id or not user.active:
        raise ServiceError("Choose an active teacher from this organisation.")
    if cls.co_teacher_id == user.id:
        cls.co_teacher_id = None
    cls.teacher_id = user.id
    _flush()
    audit(cls.organisation_id, "class.reassign", actor, class_id=cls.id)


def end_class(cls, actor):
    """Stop a class: future sessions are cancelled (kept), the class becomes inactive."""
    tz = cls.organisation.time_zone
    today = today_local(tz)
    for s in Session.query.filter(Session.class_id == cls.id, Session.date > today,
                                  Session.status == "scheduled").all():
        if not s.attendance:
            s.status = "cancelled"
    _flush()  # before the end date changes (the session trigger checks dates)
    if cls.is_weekly:
        last = max(today, cls.first_date)
        if cls.end_date is None or cls.end_date > last:
            cls.end_date = last
    cls.active = False
    audit(cls.organisation_id, "class.end", actor, class_id=cls.id)


# ---------- sessions ----------
def new_qr_token():
    return secrets.token_urlsafe(24)


def _horizon(cls, weeks):
    end = today_local(cls.organisation.time_zone) + timedelta(weeks=weeks)
    if cls.end_date:
        end = min(end, cls.end_date)
    return end


def _add_session(cls, d):
    s = Session(organisation_id=cls.organisation_id, class_id=cls.id, date=d, status="scheduled",
                starts_at=local_to_utc(d, cls.start_time, cls.organisation.time_zone),
                qr_token=new_qr_token() if cls.qr_checkin_enabled else None)
    db.session.add(s)
    return s


def ensure_sessions(cls: Class, weeks: int = 12) -> int:
    """Create missing sessions: the single date of a one-off class, or the weekly dates from
    first_date up to the rolling horizon (and never after the class's end date)."""
    if not cls.active:
        return 0
    existing = {d for (d,) in db.session.query(Session.date).filter_by(class_id=cls.id)}
    if not cls.is_weekly:
        if cls.first_date in existing:
            return 0
        _add_session(cls, cls.first_date)
        return 1
    # History is only backfilled for a brand-new class. Afterwards we generate from today.
    start = cls.first_date if not existing else max(cls.first_date, today_local(cls.organisation.time_zone))
    created = 0
    for d in occurrence_dates(cls.first_date, cls.py_weekday, start, _horizon(cls, weeks)):
        if d not in existing:
            _add_session(cls, d)
            created += 1
    return created


def top_up_all(weeks: int = 12) -> int:
    n = 0
    for cls in Class.query.join(Organisation).filter(Organisation.active.is_(True), Class.active.is_(True)):
        n += ensure_sessions(cls, weeks)
    commit()
    return n


def reschedule_future(cls: Class):
    """After the start time changes, move only future sessions that have no attendance."""
    tz = cls.organisation.time_zone
    q = Session.query.filter(Session.class_id == cls.id, Session.date >= today_local(tz))
    if cls.end_date:
        q = q.filter(Session.date <= cls.end_date)
    for s in q.all():
        if not s.attendance:
            s.starts_at = local_to_utc(s.date, cls.start_time, tz)


def set_session_status(s: Session, status: str, actor):
    if status not in ("scheduled", "cancelled"):
        raise ServiceError("Invalid status")
    before = s.status
    s.status = status
    _flush()  # the session trigger may say no: turn that into a friendly message now
    audit(s.organisation_id, f"session.{status}", actor, class_id=s.class_id,
          session_id=s.id, before={"status": before}, after={"status": status})


def ensure_qr_token(s: Session):
    if not s.qr_token:
        s.qr_token = new_qr_token()


# ---------- attendance ----------
def _check_recordable(s: Session):
    if s.status == "cancelled":
        raise ServiceError("This session is cancelled.")
    if s.date > today_local(s.class_.organisation.time_zone):
        raise ServiceError("This session is in the future and cannot be recorded yet.")


def open_enrolment(cls, student):
    return Enrolment.query.filter_by(class_id=cls.id, student_id=student.id, end_date=None).first()


def record(s: Session, student: Student, status: str, actor):
    """A teacher records present / late / absent / excused. A record is corrected, never deleted."""
    _check_recordable(s)
    if student.organisation_id != s.organisation_id:
        raise ServiceError("Student not found.")
    if status not in STATUSES:
        raise ServiceError("Invalid status")
    if not open_enrolment(s.class_, student):
        enrol(s.class_, student)
    row = Attendance.query.filter_by(session_id=s.id, student_id=student.id).first()
    if row:
        if row.status == status and row.source == "teacher":
            return row
        before = {"status": row.status}
        row.status, row.source, row.recorded_by_user_id = status, "teacher", actor.id
        row.recorded_at, row.enrolled = now_utc(), True
        audit(s.organisation_id, "attendance.update", actor, s.class_id, s.id, row.id, before,
              {"status": status}, student_id=student.id)
        return row
    row = Attendance(organisation_id=s.organisation_id, session_id=s.id, student_id=student.id,
                     status=status, source="teacher", enrolled=True, recorded_by_user_id=actor.id,
                     recorded_at=now_utc())
    db.session.add(row)
    _flush()
    audit(s.organisation_id, "attendance.create", actor, s.class_id, s.id, row.id, None,
          {"status": status}, student_id=student.id)
    return row


def mark_all_present(s: Session, actor) -> int:
    _check_recordable(s)
    done = {a.student_id for a in s.attendance if a.student_id}
    n = 0
    for e in s.class_.current_enrolments:
        if e.student_id not in done and e.student.active:
            record(s, e.student, "present", actor)
            n += 1
    return n


# ---------- QR check-in ----------
def checkin_window(s: Session):
    c = s.class_
    return (s.starts_at - timedelta(minutes=c.checkin_opens_before_minutes),
            s.starts_at + timedelta(minutes=c.checkin_closes_after_minutes))


def checkin_state(s: Session) -> str:
    """open | not_open | closed | cancelled | disabled"""
    c = s.class_
    if not c.qr_checkin_enabled or not c.active or not c.organisation.active:
        return "disabled"
    if s.status == "cancelled":
        return "cancelled"
    opens, closes = checkin_window(s)
    now = now_utc()
    if now < opens:
        return "not_open"
    if now > closes:
        return "closed"
    return "open"


def self_checkin(s: Session, name: str, mobile: str):
    state = checkin_state(s)
    if state != "open":
        raise ServiceError(state)
    name = (name or "").strip()
    mobile = norm_mobile(mobile)
    if not name or len(name) > 200:
        raise ServiceError("invalid_name")
    if not valid_mobile(mobile):
        raise ServiceError("invalid_mobile")
    c = s.class_
    student = Student.query.filter_by(organisation_id=c.organisation_id, mobile=mobile).first()
    if student and Attendance.query.filter_by(session_id=s.id, student_id=student.id).first():
        raise ServiceError("duplicate")
    if Attendance.query.filter_by(session_id=s.id, submitted_mobile=mobile).first():
        raise ServiceError("duplicate")
    late = now_utc() > s.starts_at + timedelta(minutes=c.late_after_minutes)
    enrolled = bool(student and open_enrolment(c, student))
    row = Attendance(organisation_id=c.organisation_id, session_id=s.id,
                     student_id=student.id if student else None, submitted_name=name,
                     submitted_mobile=mobile, status="late" if late else "present", source="self",
                     enrolled=enrolled, recorded_at=now_utc())
    db.session.add(row)
    _flush()
    audit(c.organisation_id, "attendance.self_checkin", None, c.id, s.id, row.id, None,
          {"status": row.status, "enrolled": enrolled}, student_id=row.student_id)
    return row


def resolve_unmatched(att: Attendance, actor, email=None, nationality_id=None):
    """Accept a QR check-in from someone not enrolled: link (or register) the student and enrol them.
    Registering someone new needs their email and nationality, as the database requires both."""
    if att.status == "rejected":
        raise ServiceError("This check-in was rejected.")
    s = att.session
    c = s.class_
    student = att.student or Student.query.filter_by(organisation_id=c.organisation_id,
                                                     mobile=att.submitted_mobile).first()
    if student is None:
        student, _ = create_student(c.organisation_id, att.submitted_name, email, att.submitted_mobile,
                                    nationality_id)
    other = Attendance.query.filter(Attendance.session_id == s.id, Attendance.student_id == student.id,
                                    Attendance.id != att.id).first()
    if other:
        raise ServiceError("That student already has attendance for this session.")
    att.student_id = student.id
    if not open_enrolment(c, student):
        enrol(c, student)
    att.enrolled = True
    _flush()
    audit(c.organisation_id, "attendance.resolve", actor, c.id, s.id, att.id,
          {"enrolled": False}, {"enrolled": True}, student_id=student.id)
    return student


def reject_checkin(att: Attendance, actor):
    """Decline a QR self check-in (e.g. a stranger or a mistyped number). The record is kept."""
    if att.source != "self":
        raise ServiceError("Only a QR self check-in can be rejected.")
    if att.status == "rejected":
        return
    before = att.status
    att.status = "rejected"
    _flush()
    audit(att.organisation_id, "attendance.reject", actor, att.session.class_id, att.session_id, att.id,
          {"status": before}, {"status": "rejected"}, student_id=att.student_id)


# ---------- students ----------
def create_student(org_id, name, email, mobile, nationality_id) -> tuple[Student, bool]:
    """An existing student (same email) is returned unchanged."""
    name, email, mobile = (name or "").strip(), norm_email(email), norm_mobile(mobile)
    if not name or len(name) > 200:
        raise ServiceError("Enter the student's name.")
    if not valid_email(email):
        raise ServiceError("Enter a valid email address.")
    existing = Student.query.filter_by(organisation_id=org_id, email=email).first()
    if existing:
        return existing, False
    if not valid_mobile(mobile):
        raise ServiceError(MOBILE_HELP)
    country = db.session.get(Country, _to_int(nationality_id) or 0)
    if country is None:
        raise ServiceError("Choose a nationality.")
    if Student.query.filter_by(organisation_id=org_id, mobile=mobile).first():
        raise ServiceError("A student with that mobile number is already registered.")
    st = Student(organisation_id=org_id, name=name, email=email, mobile=mobile,
                 nationality=country.id, active=True)
    db.session.add(st)
    _flush()
    return st, True


def enrol(cls: Class, student: Student) -> bool:
    if student.organisation_id != cls.organisation_id:
        raise ServiceError("Student not found.")
    if not student.active:
        raise ServiceError("This student is inactive. Reactivate them first.")
    if open_enrolment(cls, student):
        return False
    db.session.add(Enrolment(organisation_id=cls.organisation_id, class_id=cls.id, student_id=student.id,
                             start_date=today_local(cls.organisation.time_zone)))
    return True


def unenrol(cls: Class, student: Student):
    """Take a student out of a class: the enrolment is kept and marked ended."""
    e = open_enrolment(cls, student)
    if e:
        e.end_date = max(today_local(cls.organisation.time_zone), e.start_date)


def set_student_active(student: Student, active: bool, actor):
    """Make a student inactive (e.g. when they finish) or active again. Making them inactive
    also ends their open enrolments. Their attendance history is kept."""
    if not active:
        for e in Enrolment.query.filter_by(student_id=student.id, end_date=None):
            e.end_date = max(today_local(e.class_.organisation.time_zone), e.start_date)
    student.active = active
    _flush()
    audit(student.organisation_id, "student.activate" if active else "student.deactivate", actor,
          student_id=student.id)


# ---------- CSV import ----------
_HEADER_NAMES = {"name", "full name", "student_name", "student name"}
_HEADER_EMAILS = {"email", "e-mail", "email address", "student_email", "student email"}


def parse_csv(text: str):
    """Columns: name, email, mobile, nationality (country name or two-letter code). Header row optional.
    Return list of dicts: name, email, mobile, nationality, status (new|existing|invalid|duplicate), error."""
    text = text.lstrip("﻿")
    rows = list(csv.reader(io.StringIO(text)))
    out, seen_emails, seen_mobiles = [], set(), set()
    for i, r in enumerate(rows):
        if not r or not any(c.strip() for c in r):
            continue
        cell = lambda n: r[n].strip() if len(r) > n else ""  # noqa: E731
        name, email, mobile, nationality = cell(0), norm_email(cell(1)), norm_mobile(cell(2)), cell(3)
        if i == 0 and name.lower() in _HEADER_NAMES and email in _HEADER_EMAILS:
            continue
        item = {"line": i + 1, "name": name, "email": email, "mobile": mobile, "nationality": nationality,
                "country_id": None, "status": "new", "error": ""}
        if not name:
            item.update(status="invalid", error="Missing name")
        elif not valid_email(email):
            item.update(status="invalid", error="Invalid email")
        elif not valid_mobile(mobile):
            item.update(status="invalid", error="Invalid mobile (use +country code)")
        elif not nationality:
            item.update(status="invalid", error="Missing nationality")
        elif email in seen_emails or mobile in seen_mobiles:
            item.update(status="duplicate", error="Repeated in file")
        seen_emails.add(email)
        seen_mobiles.add(mobile)
        out.append(item)
    return out


def preview_import(org_id, rows):
    existing = {e for (e,) in db.session.query(Student.email).filter_by(organisation_id=org_id)}
    mobiles = {m for (m,) in db.session.query(Student.mobile).filter_by(organisation_id=org_id)}
    for r in rows:
        if r["status"] != "new":
            continue
        if r["email"] in existing:
            r["status"] = "existing"
            continue
        country = find_country(r["nationality"])
        if country is None:
            r.update(status="invalid", error="Unknown nationality")
        elif r["mobile"] in mobiles:
            r.update(status="invalid", error="Mobile already registered")
        else:
            r["country_id"] = country.id
    return rows


def apply_import(org_id, rows, cls: Class | None, actor):
    created = linked = 0
    for r in preview_import(org_id, rows):
        if r["status"] not in ("new", "existing"):
            continue
        st, was_new = create_student(org_id, r["name"], r["email"], r["mobile"], r["country_id"])
        created += was_new
        linked += not was_new
        if cls is not None and st.active:
            enrol(cls, st)
    audit(org_id, "students.import", actor, class_id=cls.id if cls else None,
          after={"created": created, "linked": linked})
    return created, linked


# ---------- organisations & users ----------
def create_user(org: Organisation, name, email, mobile, role="teacher"):
    name, email, mobile = (name or "").strip(), norm_email(email), norm_mobile(mobile)
    if not name:
        raise ServiceError("Enter a name.")
    if not valid_email(email):
        raise ServiceError("Enter a valid email address.")
    if not valid_mobile(mobile):
        raise ServiceError(MOBILE_HELP)
    if User.query.filter(func.lower(User.email) == email).first():
        raise ServiceError("That email is already in use.")
    if User.query.filter_by(mobile=mobile).first():
        raise ServiceError("That mobile number is already in use.")
    pw = new_temp_password()
    u = User(organisation_id=org.id, name=name, email=email, mobile=mobile, role=role,
             active=True, must_change_password=True)
    u.set_password(pw)
    db.session.add(u)
    _flush()
    return u, pw


def _check_org_fields(name, tz, privacy_email, org_id=None):
    name = (name or "").strip()
    if not name:
        raise ServiceError("Enter the organisation name.")
    same = Organisation.query.filter(Organisation.name == name)  # the column ignores upper/lower case
    if org_id is not None:
        same = same.filter(Organisation.id != org_id)
    if same.first():
        raise ServiceError("An organisation with that name already exists.")
    zone = find_time_zone(tz)
    if zone is None:
        raise ServiceError("Choose a valid time zone.")
    privacy_email = norm_email(privacy_email)
    if not valid_email(privacy_email):
        raise ServiceError("Enter a valid privacy contact email.")
    return name, zone, privacy_email


def create_organisation(name, tz, privacy_email, admin_name, admin_email, admin_mobile,
                        label_set="class", actor=None):
    name, zone, privacy_email = _check_org_fields(name, tz, privacy_email)
    if label_set not in LABEL_SETS:
        raise ServiceError("Choose a label set.")
    org = Organisation(name=name, time_zone_id=zone.id, privacy_contact_email=privacy_email, active=True,
                       **LABEL_SETS[label_set])
    db.session.add(org)
    _flush()
    admin, pw = create_user(org, admin_name, admin_email, admin_mobile, "admin")
    audit(org.id, "org.create", actor)
    return org, admin, pw


def update_organisation(org: Organisation, name, tz, privacy_email, active, actor, labels=None):
    name, zone, privacy_email = _check_org_fields(name, tz, privacy_email, org.id)
    if labels is not None and any(k in labels for k in LABEL_FIELDS):
        clean = {k: (labels.get(k) or "").strip() for k in LABEL_FIELDS}
        if not all(clean.values()):
            raise ServiceError("Fill in all six labels.")
        for k, v in clean.items():
            setattr(org, k, v[:60])
    org.name, org.time_zone_id, org.privacy_contact_email, org.active = name, zone.id, privacy_email, active
    audit(org.id, "org.update", actor)


def update_admin_details(admin: User, name, email, mobile):
    name, email, mobile = (name or "").strip(), norm_email(email), norm_mobile(mobile)
    if not name:
        raise ServiceError("Enter the admin's name.")
    if not valid_email(email):
        raise ServiceError("Enter a valid admin email address.")
    if not valid_mobile(mobile):
        raise ServiceError(MOBILE_HELP)
    if User.query.filter(func.lower(User.email) == email, User.id != admin.id).first():
        raise ServiceError("That email is already in use.")
    if User.query.filter(User.mobile == mobile, User.id != admin.id).first():
        raise ServiceError("That mobile number is already in use.")
    admin.name, admin.email, admin.mobile = name, email, mobile


def replace_admin(org: Organisation, name, email, mobile, actor):
    """The current admin becomes an inactive teacher (kept, never deleted)."""
    old = get_active_admin(org.id)
    if old:
        old.role = "teacher"
        old.active = False
        _flush()
    admin, pw = create_user(org, name, email, mobile, "admin")
    audit(org.id, "org.replace_admin", actor)
    return admin, pw
