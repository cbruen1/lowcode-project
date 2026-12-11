"""Pages for admins and teachers: classes, sessions, attendance, students, audit log.
(The blueprint keeps its old internal name "tutor"; users see the organisation's own labels.)"""
import hashlib
import json
from datetime import date, time

import qrcode
from flask import Blueprint, abort, current_app, flash, jsonify, redirect, render_template, request, url_for
from flask_login import current_user
from sqlalchemy import func

from ..extensions import db
from ..models import Attendance, AuditLog, Enrolment, Session
from ..security import (admin_required, get_class_or_404, get_session_or_404, get_student_or_404,
                        login_required_user)
from .. import services
from ..timeutil import next_weekday_on_or_after, today_local, utc_to_local

bp = Blueprint("tutor", __name__)


def _org():
    return current_user.organisation


def _int(v, default, lo, hi):
    try:
        return max(lo, min(hi, int(v)))
    except (TypeError, ValueError):
        return default


def _date(v):
    try:
        return date.fromisoformat(v or "")
    except (TypeError, ValueError):
        return None


def _parse_class_form(f, teacher_id):
    """The fields that can be set both when creating and when editing a class."""
    name = (f.get("name") or "").strip()
    if not name:
        raise services.ServiceError("Enter a name.")
    description = (f.get("description") or "").strip()
    if not description:
        raise services.ServiceError("Enter a description.")
    try:
        hh, mm = (f.get("start_time") or "").split(":")[:2]
        start = time(int(hh), int(mm))
    except (TypeError, ValueError):
        raise services.ServiceError("Choose a start time.")
    co_id = f.get("co_teacher_id", type=int)
    if co_id:
        co = services.get_user(co_id, current_user.organisation_id)
        if co is None or not co.active or co.id == teacher_id:
            raise services.ServiceError("Choose a different co-teacher.")
    return dict(
        name=name[:200], description=description[:2000], start_time=start,
        duration_minutes=_int(f.get("duration_minutes"), 120, 5, 600),
        late_after_minutes=_int(f.get("late_after_minutes"), 15, 0, 240),
        qr_checkin_enabled=f.get("qr_checkin_enabled") == "1",
        checkin_opens_before_minutes=_int(f.get("checkin_opens_before_minutes"), 15, 0, 240),
        checkin_closes_after_minutes=_int(f.get("checkin_closes_after_minutes"), 30, 0, 600),
        co_teacher_id=co_id or None,
    )


def _parse_schedule(f):
    """class_type, weekday (1 = Monday), first_date and end_date for a new class."""
    class_type = f.get("class_type") or "weekly"
    if class_type not in ("weekly", "one-off"):
        raise services.ServiceError("Choose weekly or one-off.")
    first = _date(f.get("first_date"))
    if first is None:
        raise services.ServiceError("Choose a valid date for the first class.")
    if class_type == "one-off":
        return dict(class_type="one-off", weekday=None, first_date=first, end_date=None)
    weekday = f.get("weekday", type=int)
    if weekday not in range(1, 8):
        raise services.ServiceError("Choose a weekday.")
    first = next_weekday_on_or_after(first, weekday - 1)  # the first date must fall on the weekday
    end = _date(f.get("end_date")) if f.get("end_date") else None
    if f.get("end_date") and end is None:
        raise services.ServiceError("Choose a valid last date.")
    if end is not None and end < first:
        raise services.ServiceError("The last date can't be before the first class.")
    return dict(class_type="weekly", weekday=weekday, first_date=first, end_date=end)


def _co_teacher_choices(teacher_id):
    return [u for u in services.list_users(current_user.organisation_id, active_only=True) if u.id != teacher_id]


# ---------------- classes ----------------
@bp.route("/classes")
@login_required_user
def classes():
    today = today_local(_org().time_zone)
    items = []
    for c in services.list_classes(current_user):
        services.ensure_sessions(c)
        nxt = Session.query.filter(Session.class_id == c.id, Session.date >= today,
                                   Session.status == "scheduled").order_by(Session.date).first()
        items.append((c, nxt, len(c.current_enrolments)))
    services.commit()
    active = [i for i in items if i[0].active]
    ended = [i for i in items if not i[0].active]
    return render_template("classes.html", active=active, ended=ended)


@bp.route("/classes/new", methods=["GET", "POST"])
@login_required_user
def class_new():
    error, f = None, request.form
    if request.method == "POST":
        try:
            data = _parse_class_form(f, current_user.id)
            data.update(_parse_schedule(f))
            c = services.create_class(_org(), current_user, data, current_user)
            services.commit()
            return redirect(url_for("tutor.class_detail", class_id=c.id))
        except services.ServiceError as e:
            db.session.rollback()
            error = str(e)
    return render_template("class_form.html", cls=None, error=error, f=f, today=today_local(_org().time_zone),
                           co_teachers=_co_teacher_choices(current_user.id))


@bp.route("/classes/<int:class_id>")
@login_required_user
def class_detail(class_id):
    c = get_class_or_404(class_id)
    services.ensure_sessions(c)
    services.commit()
    today = today_local(_org().time_zone)
    sessions = Session.query.filter_by(class_id=c.id).order_by(Session.date).all()
    upcoming = [s for s in sessions if s.date >= today][:8]
    past = [s for s in sessions if s.date < today][-8:][::-1]
    counts = {}
    for sid, st, n in db.session.query(Attendance.session_id, Attendance.status, func.count()) \
            .filter(Attendance.session_id.in_([s.id for s in sessions] or [0])).group_by(
            Attendance.session_id, Attendance.status):
        counts.setdefault(sid, {})[st] = n
    roster = sorted(c.current_enrolments, key=lambda e: e.student.name.lower())
    enrolled_ids = {e.student_id for e in roster}
    available = [s for s in services.list_students(c.organisation_id, active_only=True) if s.id not in enrolled_ids]
    teachers = services.list_users(c.organisation_id, active_only=True) if current_user.is_admin else []
    return render_template("class_detail.html", cls=c, upcoming=upcoming, past=past, counts=counts,
                           today=today, available=available, teachers=teachers, roster=roster)


@bp.route("/classes/<int:class_id>/edit", methods=["GET", "POST"])
@login_required_user
def class_edit(class_id):
    c = get_class_or_404(class_id)
    error, f = None, request.form
    if request.method == "POST":
        try:
            data = _parse_class_form(f, c.teacher_id)
            new_end = c.end_date
            if c.is_weekly:
                new_end = _date(f.get("end_date")) if f.get("end_date") else None
                if f.get("end_date") and new_end is None:
                    raise services.ServiceError("Choose a valid last date.")
            services.update_class(c, data, new_end, current_user)
            services.commit()
            flash("Saved.", "ok")
            return redirect(url_for("tutor.class_detail", class_id=c.id))
        except services.ServiceError as e:
            db.session.rollback()
            error = str(e)
    return render_template("class_form.html", cls=c, error=error, f=f, today=today_local(_org().time_zone),
                           co_teachers=_co_teacher_choices(c.teacher_id))


@bp.route("/classes/<int:class_id>/end", methods=["POST"])
@login_required_user
def class_end(class_id):
    c = get_class_or_404(class_id)
    try:
        services.end_class(c, current_user)
        services.commit()
        flash("Ended. Future sessions are cancelled; past sessions and attendance are kept.", "ok")
    except services.ServiceError as e:
        db.session.rollback()
        flash(str(e), "error")
    return redirect(url_for("tutor.class_detail", class_id=c.id))


@bp.route("/classes/<int:class_id>/owner", methods=["POST"])
@admin_required
def class_owner(class_id):
    c = get_class_or_404(class_id)
    u = services.get_user(request.form.get("teacher_id", type=int) or 0, c.organisation_id)
    if u is None or not u.active:
        abort(404)
    try:
        services.set_class_teacher(c, u, current_user)
        services.commit()
        flash("Owner changed.", "ok")
    except services.ServiceError as e:
        db.session.rollback()
        flash(str(e), "error")
    return redirect(url_for("tutor.class_detail", class_id=c.id))


@bp.route("/classes/<int:class_id>/enrol", methods=["POST"])
@login_required_user
def class_enrol(class_id):
    c = get_class_or_404(class_id)
    st = get_student_or_404(request.form.get("student_id", type=int) or 0)
    try:
        services.enrol(c, st)
        services.commit()
    except services.ServiceError as e:
        db.session.rollback()
        flash(str(e), "error")
    return redirect(url_for("tutor.class_detail", class_id=c.id) + "#roster")


@bp.route("/classes/<int:class_id>/unenrol", methods=["POST"])
@login_required_user
def class_unenrol(class_id):
    c = get_class_or_404(class_id)
    st = get_student_or_404(request.form.get("student_id", type=int) or 0)
    try:
        services.unenrol(c, st)
        services.commit()
    except services.ServiceError as e:
        db.session.rollback()
        flash(str(e), "error")
    return redirect(url_for("tutor.class_detail", class_id=c.id) + "#roster")


@bp.route("/classes/<int:class_id>/import", methods=["GET", "POST"])
@login_required_user
def class_import(class_id):
    c = get_class_or_404(class_id)
    return _import_view(c)


@bp.route("/students/import", methods=["GET", "POST"])
@login_required_user
def students_import():
    return _import_view(None)


def _import_view(cls):
    rows, text, error = None, "", None
    if request.method == "POST":
        if request.form.get("confirm") == "1":
            text = request.form.get("csv", "")
            rows = services.parse_csv(text)
            try:
                created, linked = services.apply_import(current_user.organisation_id, rows, cls, current_user)
                services.commit()
                flash(f"Imported: {created} new, {linked} already registered.", "ok")
                return redirect(url_for("tutor.class_detail", class_id=cls.id) if cls else url_for("tutor.students"))
            except services.ServiceError as e:
                db.session.rollback()
                error = str(e)
                rows = services.preview_import(current_user.organisation_id, services.parse_csv(text))
                return render_template("import.html", cls=cls, rows=rows, text=text, error=error)
        upload = request.files.get("file")
        raw = upload.read() if upload and upload.filename else (request.form.get("csv", "").encode())
        try:
            text = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = ""
            error = "Please save the file as UTF-8 CSV."
        if text and not error:
            rows = services.preview_import(current_user.organisation_id, services.parse_csv(text))
            if not rows:
                error = "No rows found. Use four columns: name, email, mobile, nationality."
                rows = None
    return render_template("import.html", cls=cls, rows=rows, text=text, error=error)


# ---------------- sessions ----------------
def _session_data(s):
    att = {a.student_id: a for a in s.attendance if a.student_id}
    enrolled = sorted((e.student for e in s.class_.current_enrolments), key=lambda st: st.name.lower())
    review = [a for a in s.attendance if not a.enrolled and a.status != "rejected"]
    rejected = [a for a in s.attendance if a.status == "rejected"]
    return att, enrolled, review, rejected


def _live_version(s):
    """Changes whenever anything about the session's attendance changes."""
    rows = db.session.query(Attendance.id, Attendance.status, Attendance.enrolled, Attendance.student_id) \
        .filter_by(session_id=s.id).order_by(Attendance.id).all()
    return hashlib.sha1(f"{s.status}|{rows}".encode()).hexdigest()[:16]


@bp.route("/sessions/<int:session_id>")
@login_required_user
def session_view(session_id):
    s = get_session_or_404(session_id)
    att, enrolled, review, rejected = _session_data(s)
    counted = [a for a in s.attendance if a.status != "rejected"]
    counts = {k: sum(1 for a in counted if a.status == k) for k in ("present", "late", "absent", "excused")}
    counts["pending"] = sum(1 for st in enrolled if st.id not in att)
    in_future = s.date > today_local(_org().time_zone)
    tile_students = enrolled
    # Students recorded but no longer enrolled still appear
    extra_ids = {a.student_id for a in counted if a.student_id} - {st.id for st in enrolled}
    if extra_ids:
        tile_students = enrolled + [services.get_student(i) for i in sorted(extra_ids)]
    enrolled_ids = {st.id for st in enrolled}
    others = [st for st in services.list_students(s.organisation_id, active_only=True)
              if st.id not in enrolled_ids and st.id not in extra_ids]
    return render_template("session.html", s=s, cls=s.class_, att=att, students=tile_students,
                           review=review, rejected=rejected, counts=counts, in_future=in_future,
                           others=others, countries=services.list_countries() if review else [],
                           live_version=_live_version(s))


@bp.route("/sessions/<int:session_id>/live.json")
@login_required_user
def session_live(session_id):
    s = get_session_or_404(session_id)
    return jsonify(v=_live_version(s))


def _back(s, anchor=""):
    return redirect(url_for("tutor.session_view", session_id=s.id) + anchor)


@bp.route("/sessions/<int:session_id>/mark", methods=["POST"])
@login_required_user
def session_mark(session_id):
    s = get_session_or_404(session_id)
    st = get_student_or_404(request.form.get("student_id", type=int) or 0)
    try:
        services.record(s, st, request.form.get("status", ""), current_user)
        services.commit()
    except services.ServiceError as e:
        db.session.rollback()
        flash(str(e), "error")
    return _back(s, f"#st{st.id}")


@bp.route("/sessions/<int:session_id>/mark-all", methods=["POST"])
@login_required_user
def session_mark_all(session_id):
    s = get_session_or_404(session_id)
    try:
        services.mark_all_present(s, current_user)
        services.commit()
    except services.ServiceError as e:
        db.session.rollback()
        flash(str(e), "error")
    return _back(s)


@bp.route("/sessions/<int:session_id>/add", methods=["POST"])
@login_required_user
def session_add(session_id):
    s = get_session_or_404(session_id)
    st = get_student_or_404(request.form.get("student_id", type=int) or 0)
    try:
        services.record(s, st, "present", current_user)
        services.commit()
    except services.ServiceError as e:
        db.session.rollback()
        flash(str(e), "error")
    return _back(s, f"#st{st.id}")


@bp.route("/sessions/<int:session_id>/<action>", methods=["POST"])
@login_required_user
def session_status(session_id, action):
    if action not in ("cancel", "restore"):
        abort(404)
    s = get_session_or_404(session_id)
    try:
        services.set_session_status(s, "cancelled" if action == "cancel" else "scheduled", current_user)
        services.commit()
    except services.ServiceError as e:
        db.session.rollback()
        flash(str(e), "error")
    return _back(s)


@bp.route("/sessions/<int:session_id>/resolve/<int:att_id>", methods=["POST"])
@login_required_user
def session_resolve(session_id, att_id):
    s = get_session_or_404(session_id)
    a = services.get_attendance(att_id, s.id)
    if a is None:
        abort(404)
    try:
        services.resolve_unmatched(a, current_user, request.form.get("email"), request.form.get("nationality"))
        services.commit()
    except services.ServiceError as e:
        db.session.rollback()
        flash(str(e), "error")
    return _back(s)


@bp.route("/sessions/<int:session_id>/reject/<int:att_id>", methods=["POST"])
@login_required_user
def session_reject(session_id, att_id):
    s = get_session_or_404(session_id)
    a = services.get_attendance(att_id, s.id)
    if a is None:
        abort(404)
    try:
        services.reject_checkin(a, current_user)
        services.commit()
        flash("Check-in rejected. The record is kept.", "ok")
    except services.ServiceError as e:
        db.session.rollback()
        flash(str(e), "error")
    return _back(s)


@bp.route("/sessions/<int:session_id>/qr")
@login_required_user
def session_qr(session_id):
    s = get_session_or_404(session_id)
    if not s.class_.qr_checkin_enabled:
        flash("Turn on QR check-in first.", "error")
        return redirect(url_for("tutor.class_edit", class_id=s.class_id))
    if not s.qr_token:
        try:
            services.ensure_qr_token(s)
            services.commit()
        except services.ServiceError as e:
            db.session.rollback()
            flash(str(e), "error")
            return _back(s)
    url = current_app.config["BASE_URL"].rstrip("/") + url_for("checkin.checkin", token=s.qr_token)
    return render_template("qr.html", s=s, cls=s.class_, url=url, svg=_qr_path(url),
                           state=services.checkin_state(s),
                           opens_local=utc_to_local(services.checkin_window(s)[0], _org().time_zone),
                           live_version=_live_version(s))


def _qr_path(data):
    """QR as one SVG path built from the module matrix (no inline styles, CSP safe)."""
    qr = qrcode.QRCode(border=0, error_correction=qrcode.constants.ERROR_CORRECT_M)
    qr.add_data(data)
    qr.make(fit=True)
    m = qr.get_matrix()
    n = len(m)
    parts = []
    for y, row in enumerate(m):
        x = 0
        while x < n:
            if row[x]:
                start = x
                while x < n and row[x]:
                    x += 1
                parts.append(f"M{start} {y}h{x - start}v1h-{x - start}z")
            else:
                x += 1
    return n, "".join(parts)


# ---------------- grid ----------------
@bp.route("/classes/<int:class_id>/grid")
@login_required_user
def class_grid(class_id):
    c = get_class_or_404(class_id)
    today = today_local(_org().time_zone)
    sessions = Session.query.filter(Session.class_id == c.id, Session.date <= today) \
        .order_by(Session.date.desc()).limit(26).all()[::-1]
    ids = [s.id for s in sessions] or [0]
    cell = {(a.session_id, a.student_id): a.status for a in
            Attendance.query.filter(Attendance.session_id.in_(ids), Attendance.student_id.isnot(None),
                                    Attendance.status != "rejected")}
    roster = sorted((e.student for e in c.current_enrolments), key=lambda st: st.name.lower())
    return render_template("grid.html", cls=c, sessions=sessions, roster=roster, cell=cell)


# ---------------- students ----------------
@bp.route("/students", methods=["GET", "POST"])
@login_required_user
def students():
    org_id = current_user.organisation_id
    error = None
    if request.method == "POST":
        try:
            st, was_new = services.create_student(org_id, request.form.get("name"), request.form.get("email"),
                                                  request.form.get("mobile"), request.form.get("nationality"))
            services.commit()
            flash("Added." if was_new else "That email is already registered; showing the existing record.", "ok")
            return redirect(url_for("tutor.students", selected=st.id))
        except services.ServiceError as e:
            db.session.rollback()
            error = str(e)
    q = (request.args.get("q") or "").strip()
    people = services.list_students(org_id, q)
    selected, detail = None, None
    sel_id = request.args.get("selected", type=int)
    if sel_id:
        selected = services.get_student(sel_id, org_id)
        if selected:
            open_ids = {e.class_id for e in Enrolment.query.filter_by(student_id=selected.id, end_date=None)}
            classes = [c for c in services.list_classes(current_user) if c.id in open_ids]
            total = Attendance.query.filter_by(student_id=selected.id)
            detail = dict(classes=classes, **{k: total.filter_by(status=k).count()
                                              for k in ("present", "late", "absent", "excused")})
    return render_template("students.html", people=people, q=q, selected=selected, detail=detail, error=error,
                           countries=services.list_countries())


@bp.route("/students/<int:student_id>/deactivate", methods=["GET", "POST"])
@login_required_user
def student_deactivate(student_id):
    st = get_student_or_404(student_id)
    if request.method == "POST":
        try:
            services.set_student_active(st, False, current_user)
            services.commit()
            flash("Made inactive. Their attendance history is kept.", "ok")
        except services.ServiceError as e:
            db.session.rollback()
            flash(str(e), "error")
        return redirect(url_for("tutor.students", selected=st.id))
    n = Attendance.query.filter_by(student_id=st.id).count()
    return render_template("student_deactivate.html", st=st, n=n)


@bp.route("/students/<int:student_id>/reactivate", methods=["POST"])
@login_required_user
def student_reactivate(student_id):
    st = get_student_or_404(student_id)
    try:
        services.set_student_active(st, True, current_user)
        services.commit()
        flash("Active again.", "ok")
    except services.ServiceError as e:
        db.session.rollback()
        flash(str(e), "error")
    return redirect(url_for("tutor.students", selected=st.id))


# ---------------- audit ----------------
@bp.route("/audit")
@login_required_user
def audit_log():
    q = AuditLog.query.filter_by(organisation_id=current_user.organisation_id)
    if not current_user.is_admin:
        ids = [c.id for c in services.list_classes(current_user)] or [0]
        q = q.filter(AuditLog.class_id.in_(ids))
    entries = q.order_by(AuditLog.id.desc()).limit(200).all()
    classes = {c.id: c for c in services.list_classes(current_user)}
    tz = _org().time_zone
    rows = []
    for e in entries:
        rows.append(dict(
            when=utc_to_local(e.timestamp, tz), actor=_actor_label(e),
            action=e.action, cls=classes.get(e.class_id), session_id=e.session_id,
            before=json.loads(e.before) if e.before else None, after=json.loads(e.after) if e.after else None))
    return render_template("audit.html", rows=rows)


def _actor_label(e):
    if e.user:
        return e.user.name
    if e.platform_owner_id:
        return "Platform"
    return "Self check-in" if e.action.startswith("attendance.self") else "System"
