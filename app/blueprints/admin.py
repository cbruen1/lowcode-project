from flask import Blueprint, abort, redirect, render_template, request, url_for
from flask_login import current_user

from ..extensions import db
from ..models import Class, new_temp_password
from ..security import admin_required
from .. import services

bp = Blueprint("admin", __name__, url_prefix="/admin")


def _teacher_or_404(uid):
    u = services.get_user(uid, current_user.organisation_id)
    if u is None or u.role != "teacher":
        abort(404)
    return u


@bp.route("/teachers", methods=["GET", "POST"])
@admin_required
def teachers():
    error = None
    if request.method == "POST":
        try:
            u, pw = services.create_user(current_user.organisation, request.form.get("name"),
                                         request.form.get("email"), request.form.get("mobile"), "teacher")
            services.audit(u.organisation_id, "teacher.create", current_user)
            services.commit()
            return render_template("temp_password.html", org=current_user.organisation, account=u,
                                   password=pw, title="Added", back=url_for("admin.teachers"))
        except services.ServiceError as e:
            db.session.rollback()
            error = str(e)
    rows = services.list_users(current_user.organisation_id, role="teacher")
    counts = {u.id: Class.query.filter_by(teacher_id=u.id, active=True).count() for u in rows}
    return render_template("teachers.html", teachers=rows, counts=counts, error=error)


@bp.route("/teachers/<int:uid>/toggle", methods=["POST"])
@admin_required
def toggle(uid):
    u = _teacher_or_404(uid)
    u.active = not u.active
    services.audit(u.organisation_id, "teacher.activate" if u.active else "teacher.deactivate", current_user)
    services.commit()
    return redirect(url_for("admin.teachers"))


@bp.route("/teachers/<int:uid>/reset", methods=["POST"])
@admin_required
def reset(uid):
    u = _teacher_or_404(uid)
    pw = new_temp_password()
    u.set_password(pw)
    u.must_change_password = True
    services.audit(u.organisation_id, "teacher.reset_password", current_user)
    services.commit()
    return render_template("temp_password.html", org=current_user.organisation, account=u, password=pw,
                           title="Password reset", back=url_for("admin.teachers"))
