import getpass
import sys

import click

from .extensions import db
from .models import PlatformOwner
from . import services


def register(app):
    @app.cli.command("init-platform-owner")
    @click.option("--name", prompt=True)
    @click.option("--email", prompt=True)
    @click.option("--password", default=None)
    def init_platform_owner(name, email, password):
        """Create the platform owner (there can only ever be one)."""
        if db.session.get(PlatformOwner, 1):
            click.echo("A platform owner already exists.")
            sys.exit(1)
        password = password or getpass.getpass("Password (min 10 chars): ")
        if len(password) < 10:
            click.echo("Password too short.")
            sys.exit(1)
        email = services.norm_email(email)
        if not services.valid_email(email):
            click.echo("Enter a valid email address.")
            sys.exit(1)
        p = PlatformOwner(id=1, name=name.strip(), email=email, must_change_password=False)
        p.set_password(password)
        db.session.add(p)
        try:
            services.commit()
        except services.ServiceError as e:
            click.echo(str(e))
            sys.exit(1)
        click.echo(f"Platform owner created: {p.email}")

    @app.cli.command("create-organisation")
    @click.option("--name", prompt=True)
    @click.option("--admin-name", prompt=True)
    @click.option("--admin-email", prompt=True)
    @click.option("--admin-mobile", prompt=True, help="International format, e.g. +353871234567")
    @click.option("--privacy-email", prompt=True)
    @click.option("--time-zone", default="Europe/Dublin")
    @click.option("--labels", type=click.Choice(["class", "event"]), default="class",
                  help="class = Class / Teacher / Student, event = Event / Organiser / Attendee")
    def create_organisation(name, admin_name, admin_email, admin_mobile, privacy_email, time_zone, labels):
        try:
            org, admin, pw = services.create_organisation(name, time_zone, privacy_email, admin_name,
                                                          admin_email, admin_mobile, labels)
            services.commit()
        except services.ServiceError as e:
            db.session.rollback()
            click.echo(str(e))
            sys.exit(1)
        click.echo(f"Organisation #{org.id} created.\nAdmin: {admin.email}\nTemporary password: {pw}")

    @app.cli.command("top-up-sessions")
    def top_up_sessions():
        """Create upcoming sessions for all active classes (run daily)."""
        click.echo(f"Created {services.top_up_all(app.config['SESSIONS_AHEAD_WEEKS'])} sessions.")

    @app.cli.command("seed-demo")
    def seed_demo():
        """Create a demo organisation with a teacher, students and a weekly class."""
        from datetime import time
        from .timeutil import today_local
        org, admin, pw = services.create_organisation("Demo School", "Europe/Dublin", "privacy@demo.test",
                                                      "Demo Admin", "admin@demo.test", "+353870000001")
        teacher, tpw = services.create_user(org, "Demo Teacher", "teacher@demo.test", "+353870000002")
        ireland = services.find_country("IE")
        students = []
        for i, (n, e) in enumerate([("Aoife Murphy", "aoife@demo.test"), ("Cian O'Brien", "cian@demo.test"),
                                    ("Saoirse Walsh", "saoirse@demo.test"), ("Liam Byrne", "liam@demo.test")]):
            st, _ = services.create_student(org.id, n, e, f"+35386000000{i}", ireland.id)
            students.append(st)
        today = today_local(org.time_zone)
        c = services.create_class(org, teacher, dict(
            name="Maths 101", description="Weekly maths class", class_type="weekly",
            weekday=today.isoweekday(), first_date=today, end_date=None, start_time=time(19, 0),
            duration_minutes=60, co_teacher_id=None), admin)
        for st in students:
            services.enrol(c, st)
        services.commit()
        click.echo(f"admin@demo.test / {pw}\nteacher@demo.test / {tpw}")
