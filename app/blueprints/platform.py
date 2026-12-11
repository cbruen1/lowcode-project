from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_user
from sqlalchemy import func

from ..extensions import db, limiter
from ..models import LABEL_FIELDS, LABEL_SETS, Class, PlatformOwner, Student, User, new_temp_password
from ..security import platform_required
from .. import services

bp = Blueprint("platform", __name__, url_prefix="/platform")


@bp.route("/login", methods=["GET", "POST"])
@limiter.limit(lambda: __import__("flask").current_app.config["LOGIN_RATE"], methods=["POST"])
def login():
    error = None
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        owner = PlatformOwner.query.filter(func.lower(PlatformOwner.email) == email).first()
        if owner and owner.check_password(request.form.get("password", "")):
            login_user(owner)
            return redirect(url_for("platform.index"))
        error = "That email and password don't match."
    return render_template("login.html", error=error, platform=True)


def _org_counts(org):
    """Counts only: the platform owner never sees student data."""
    return {
        "teachers": User.query.filter_by(organisation_id=org.id, role="teacher", active=True).count(),
        "classes": Class.query.filter_by(organisation_id=org.id, active=True).count(),
        "students": Student.query.filter_by(organisation_id=org.id, active=True).count(),
    }


@bp.route("/")
@platform_required
def index():
    rows = [(o, _org_counts(o), services.get_active_admin(o.id)) for o in services.list_organisations()]
    return render_template("platform_orgs.html", rows=rows)


def _show_temp(org, user, pw, title):
    return render_template("temp_password.html", org=org, account=user, password=pw, title=title,
                           back=url_for("platform.edit_org", org_id=org.id))


def _form_page(org, admin, error, f, **extra):
    return render_template("platform_org_form.html", org=org, admin=admin, error=error, f=f,
                           tzs=services.list_time_zone_names(), label_sets=LABEL_SETS,
                           label_fields=LABEL_FIELDS, **extra)


@bp.route("/orgs/new", methods=["GET", "POST"])
@platform_required
def new_org():
    error, f = None, request.form
    if request.method == "POST":
        try:
            org, admin, pw = services.create_organisation(
                f.get("name"), f.get("time_zone", "Europe/Dublin"), f.get("privacy_contact_email"),
                f.get("admin_name"), f.get("admin_email"), f.get("admin_mobile"),
                f.get("label_set", "class"), current_user)
            services.commit()
            return _show_temp(org, admin, pw, "Organisation created")
        except services.ServiceError as e:
            db.session.rollback()
            error = str(e)
    return _form_page(None, None, error, f)


def _get_org(org_id):
    org = services.get_organisation(org_id)
    if org is None:
        abort(404)
    return org


@bp.route("/orgs/<int:org_id>", methods=["GET", "POST"])
@platform_required
def edit_org(org_id):
    org, error, f = _get_org(org_id), None, request.form
    admin = services.get_active_admin(org.id)
    if request.method == "POST":
        try:
            services.update_organisation(org, f.get("name"), f.get("time_zone"), f.get("privacy_contact_email"),
                                         f.get("active") == "1", current_user, labels=f)
            if admin and f.get("admin_name", "").strip():
                services.update_admin_details(admin, f.get("admin_name"), f.get("admin_email"),
                                              f.get("admin_mobile"))
            services.commit()
            flash("Organisation saved.", "ok")
            return redirect(url_for("platform.edit_org", org_id=org.id))
        except services.ServiceError as e:
            db.session.rollback()
            error = str(e)
    return _form_page(org, admin, error, f, counts=_org_counts(org))


@bp.route("/orgs/<int:org_id>/reset-admin", methods=["POST"])
@platform_required
def reset_admin(org_id):
    org = _get_org(org_id)
    admin = services.get_active_admin(org.id)
    if not admin:
        abort(404)
    pw = new_temp_password()
    admin.set_password(pw)
    admin.must_change_password = True
    services.audit(org.id, "org.reset_admin_password", current_user)
    services.commit()
    return _show_temp(org, admin, pw, "Admin password reset")


@bp.route("/orgs/<int:org_id>/replace-admin", methods=["POST"])
@platform_required
def replace_admin(org_id):
    org = _get_org(org_id)
    try:
        admin, pw = services.replace_admin(org, request.form.get("admin_name"), request.form.get("admin_email"),
                                           request.form.get("admin_mobile"), current_user)
        services.commit()
    except services.ServiceError as e:
        db.session.rollback()
        flash(str(e), "error")
        return redirect(url_for("platform.edit_org", org_id=org.id))
    return _show_temp(org, admin, pw, "Admin replaced")
