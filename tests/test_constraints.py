"""Every rule in the database, proven by trying to put bad data straight into it.

These tests skip the app completely. They talk to SQLite directly, so they prove
the rule lives in the database itself (schema/*.sql), not just in the app's checks.

Each test copies a fresh database built from the schema/ files (the same way
tools/migrate.py builds app.db), adds a small set of valid starting data, then
tries one bad insert, update or delete and checks the database refuses it with
the right kind of error:

    NOT NULL     a required field was left empty
    UNIQUE       a value that must never repeat was repeated
    CHECK        a value broke an allowed-values rule or a format rule
    FOREIGN KEY  a link points at something that does not exist, or at
                 something in another organisation, or a delete is blocked
    trigger      a session date that does not fit its class

Run with:  python -m unittest tests/test_constraints.py   (or: pytest)
"""
import os
import shutil
import sqlite3
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
from migrate import migrate  # noqa: E402

NOT_NULL, UNIQUE, CHECK, FOREIGN_KEY = "NOT NULL", "UNIQUE", "CHECK", "FOREIGN KEY"

BAD_EMAILS = [
    "Upper@x.test",   # not lowercase
    "a b@x.test",     # a space
    "ax.test",        # no @
    "a@@x.test",      # two @
    "@x.test",        # nothing before the @
    "a@xtest",        # no dot after the @
    "a@x.",           # nothing after the dot
]
BAD_MOBILES = [
    "0871234567",          # no + and country code
    "+0871234567",         # first digit after + is 0
    "+123456",             # too short (6 digits)
    "+1234567890123456",   # too long (16 digits)
    "+35387 123456",       # a space
    "+35387-123456",       # a dash
]
BAD_DATES = ["2026-13-01", "2026-02-30", "05/01/2026", "2026-1-5", "tomorrow"]

# One fixed INSERT per table, listing every column. Values are always passed as
# named placeholders (:name), never pasted into the SQL text.
INSERT = {
    "organisation": """
        INSERT INTO organisation (name, time_zone_id, privacy_contact_email, active,
            class_label, teacher_label, student_label,
            class_label_plural, teacher_label_plural, student_label_plural, created_at)
        VALUES (:name, :time_zone_id, :privacy_contact_email, :active,
            :class_label, :teacher_label, :student_label,
            :class_label_plural, :teacher_label_plural, :student_label_plural, :created_at)""",
    "user": """
        INSERT INTO user (organisation_id, name, email, password_hash, role, active,
            must_change_password, mobile, created_at)
        VALUES (:organisation_id, :name, :email, :password_hash, :role, :active,
            :must_change_password, :mobile, :created_at)""",
    "student": """
        INSERT INTO student (organisation_id, name, mobile, email, nationality, active, created_at)
        VALUES (:organisation_id, :name, :mobile, :email, :nationality, :active, :created_at)""",
    "class": """
        INSERT INTO class (organisation_id, teacher_id, co_teacher_id, name, description, class_type,
            weekday, start_time, duration_minutes, first_date, end_date, late_after_minutes,
            qr_checkin_enabled, checkin_opens_before_minutes, checkin_closes_after_minutes,
            active, created_at)
        VALUES (:organisation_id, :teacher_id, :co_teacher_id, :name, :description, :class_type,
            :weekday, :start_time, :duration_minutes, :first_date, :end_date, :late_after_minutes,
            :qr_checkin_enabled, :checkin_opens_before_minutes, :checkin_closes_after_minutes,
            :active, :created_at)""",
    "enrolment": """
        INSERT INTO enrolment (organisation_id, class_id, student_id, start_date, end_date)
        VALUES (:organisation_id, :class_id, :student_id, :start_date, :end_date)""",
    "session": """
        INSERT INTO session (organisation_id, class_id, date, starts_at, status, qr_token)
        VALUES (:organisation_id, :class_id, :date, :starts_at, :status, :qr_token)""",
    "attendance": """
        INSERT INTO attendance (organisation_id, session_id, student_id, submitted_name,
            submitted_mobile, status, source, enrolled, recorded_by_user_id, recorded_at)
        VALUES (:organisation_id, :session_id, :student_id, :submitted_name,
            :submitted_mobile, :status, :source, :enrolled, :recorded_by_user_id, :recorded_at)""",
    "audit_log": """
        INSERT INTO audit_log (organisation_id, user_id, platform_owner_id, action, class_id,
            session_id, attendance_id, student_id, before, after, timestamp)
        VALUES (:organisation_id, :user_id, :platform_owner_id, :action, :class_id,
            :session_id, :attendance_id, :student_id, :before, :after, :timestamp)""",
    "platform_owner": """
        INSERT INTO platform_owner (id, name, email, password_hash, must_change_password)
        VALUES (:id, :name, :email, :password_hash, :must_change_password)""",
    "country": "INSERT INTO country (name, code) VALUES (:name, :code)",
    "time_zone": "INSERT INTO time_zone (name) VALUES (:name)",
}


class DatabaseRulesTestCase(unittest.TestCase):
    """Shared set-up: a fresh database with two organisations of valid data."""

    @classmethod
    def setUpClass(cls):
        # Build one database from schema/ for this class; each test gets its own copy.
        cls._dir = tempfile.mkdtemp()
        cls._template = os.path.join(cls._dir, "template.db")
        migrate(cls._template, os.path.join(ROOT, "schema"), quiet=True)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls._dir, ignore_errors=True)

    def setUp(self):
        self.path = os.path.join(self._dir, self.id().rsplit(".", 1)[-1] + ".db")
        shutil.copy(self._template, self.path)
        self.con = sqlite3.connect(self.path, isolation_level=None)  # each statement saved at once
        self.con.execute("PRAGMA foreign_keys = ON")                  # as app/extensions.py does
        self._n = 0
        one = lambda sql, params: self.con.execute(sql, params).fetchone()[0]  # noqa: E731
        self.tz = one("SELECT id FROM time_zone WHERE name = :n", {"n": "Europe/Dublin"})
        self.ie = one("SELECT id FROM country WHERE code = :c", {"c": "IE"})

        # Organisation A and organisation B, each with a teacher, a student, a class and a session.
        self.org_a = self.add("organisation", name="Org A")
        self.org_b = self.add("organisation", name="Org B")
        self.admin_a = self.add("user", organisation_id=self.org_a, role="admin")
        self.teacher_a = self.add("user", organisation_id=self.org_a)
        self.teacher_a2 = self.add("user", organisation_id=self.org_a)
        self.teacher_b = self.add("user", organisation_id=self.org_b)
        self.student_a = self.add("student", organisation_id=self.org_a, mobile="+353861111111",
                                  email="aoife@x.test")
        self.student_b = self.add("student", organisation_id=self.org_b)
        self.class_a = self.add("class")  # weekly, Mondays, from Monday 5 Jan 2026
        self.class_b = self.add("class", organisation_id=self.org_b, teacher_id=self.teacher_b)
        self.session_a = self.add("session", date="2026-01-05", starts_at="2026-01-05 19:00")
        self.session_b = self.add("session", organisation_id=self.org_b, class_id=self.class_b,
                                  date="2026-01-05", starts_at="2026-01-05 19:00")
        self.add("platform_owner")

    def tearDown(self):
        self.con.close()

    # ---------- helpers ----------
    def _next(self):
        self._n += 1
        return self._n

    def row(self, table, **over):
        """A valid row for `table`, with any values in `over` swapped in."""
        n = self._next()
        valid = {
            "organisation": dict(name=f"Org {n}", time_zone_id=getattr(self, "tz", None),
                                 privacy_contact_email="privacy@org.test", active=1,
                                 class_label="Class", teacher_label="Teacher", student_label="Student",
                                 class_label_plural="Classes", teacher_label_plural="Teachers",
                                 student_label_plural="Students", created_at="2026-01-01"),
            "user": dict(organisation_id=getattr(self, "org_a", None), name="User", email=f"user{n}@a.test",
                         password_hash="hash", role="teacher", active=1, must_change_password=0,
                         mobile=f"+35387{n:07d}", created_at="2026-01-01"),
            "student": dict(organisation_id=getattr(self, "org_a", None), name="Student",
                            mobile=f"+35386{n:07d}", email=f"student{n}@x.test",
                            nationality=getattr(self, "ie", None), active=1, created_at="2026-01-01"),
            "class": dict(organisation_id=getattr(self, "org_a", None),
                          teacher_id=getattr(self, "teacher_a", None), co_teacher_id=None,
                          name="Class", description="About the class", class_type="weekly", weekday=1,
                          start_time="19:00", duration_minutes=120, first_date="2026-01-05", end_date=None,
                          late_after_minutes=15, qr_checkin_enabled=0, checkin_opens_before_minutes=15,
                          checkin_closes_after_minutes=30, active=1, created_at="2026-01-01"),
            "enrolment": dict(organisation_id=getattr(self, "org_a", None),
                              class_id=getattr(self, "class_a", None),
                              student_id=getattr(self, "student_a", None),
                              start_date="2026-01-05", end_date=None),
            "session": dict(organisation_id=getattr(self, "org_a", None),
                            class_id=getattr(self, "class_a", None), date="2026-01-12",
                            starts_at="2026-01-12 19:00", status="scheduled", qr_token=None),
            "attendance": dict(organisation_id=getattr(self, "org_a", None),
                               session_id=getattr(self, "session_a", None),
                               student_id=getattr(self, "student_a", None), submitted_name=None,
                               submitted_mobile=None, status="present", source="teacher", enrolled=1,
                               recorded_by_user_id=getattr(self, "teacher_a", None),
                               recorded_at="2026-01-05 19:05"),
            "audit_log": dict(organisation_id=getattr(self, "org_a", None),
                              user_id=getattr(self, "teacher_a", None), platform_owner_id=None,
                              action="attendance.create", class_id=None, session_id=None, attendance_id=None,
                              student_id=None, before=None, after=None, timestamp="2026-01-05 19:05:00"),
            "platform_owner": dict(id=1, name="Owner", email="owner@x.test", password_hash="hash",
                                   must_change_password=0),
            "country": dict(name=f"Country {n}", code="QQ"),
            "time_zone": dict(name=f"Test/Zone{n}"),
        }[table]
        valid.update(over)
        return valid

    def add(self, table, **over):
        """Insert a valid row (with any changes in `over`) and return its id."""
        return self.con.execute(INSERT[table], self.row(table, **over)).lastrowid

    def assertRejected(self, kind, table, **over):
        """Inserting this row must fail with the given kind of error."""
        with self.assertRaises(sqlite3.IntegrityError) as caught:
            self.add(table, **over)
        self.assertIn(kind, str(caught.exception))

    def assertSqlRejected(self, kind, sql, params):
        """Running this UPDATE or DELETE must fail with the given kind of error."""
        with self.assertRaises(sqlite3.IntegrityError) as caught:
            self.con.execute(sql, params)
        self.assertIn(kind, str(caught.exception))

    def assertRequired(self, table, columns):
        for column in columns:
            with self.subTest(column=column):
                self.assertRejected(NOT_NULL, table, **{column: None})


# ====================================================================== sanity check
class TestStartingData(DatabaseRulesTestCase):
    def test_a_valid_row_is_accepted_in_every_table(self):
        """Proves the bad-data tests below fail because of the one bad value, not the rest."""
        for table in ("organisation", "user", "student", "class", "enrolment", "session",
                      "attendance", "audit_log", "country", "time_zone"):
            with self.subTest(table=table):
                self.assertIsNotNone(self.add(table))

    def test_foreign_keys_are_switched_on(self):
        self.assertEqual(self.con.execute("PRAGMA foreign_keys").fetchone()[0], 1)


# ====================================================================== time_zone, country
class TestTimeZoneAndCountry(DatabaseRulesTestCase):
    def test_time_zone_name_is_required_and_unique(self):
        self.assertRejected(NOT_NULL, "time_zone", name=None)
        self.assertRejected(UNIQUE, "time_zone", name="Europe/Dublin")

    def test_country_name_and_code_are_required_and_unique(self):
        self.assertRequired("country", ["name", "code"])
        self.assertRejected(UNIQUE, "country", name="Ireland")
        self.assertRejected(UNIQUE, "country", code="IE")

    def test_country_code_is_two_capital_letters(self):
        for bad in ["ie", "IRL", "I", "I1", ""]:
            with self.subTest(code=bad):
                self.assertRejected(CHECK, "country", code=bad)


# ====================================================================== platform_owner
class TestPlatformOwner(DatabaseRulesTestCase):
    def test_only_one_platform_owner_can_exist(self):
        self.assertRejected(CHECK, "platform_owner", id=2, email="two@x.test")

    def test_required_fields(self):
        self.con.execute("DELETE FROM platform_owner")
        self.assertRequired("platform_owner", ["name", "email", "password_hash", "must_change_password"])

    def test_email_format_and_yes_no_field(self):
        self.con.execute("DELETE FROM platform_owner")
        for bad in BAD_EMAILS:
            with self.subTest(email=bad):
                self.assertRejected(CHECK, "platform_owner", email=bad)
        self.assertRejected(CHECK, "platform_owner", must_change_password=2)


# ====================================================================== organisation
class TestOrganisation(DatabaseRulesTestCase):
    def test_required_fields(self):
        self.assertRequired("organisation", [
            "name", "time_zone_id", "privacy_contact_email", "active", "class_label", "teacher_label",
            "student_label", "class_label_plural", "teacher_label_plural", "student_label_plural", "created_at"])

    def test_name_is_unique_ignoring_upper_and_lower_case(self):
        for same in ["Org A", "ORG A", "org a"]:
            with self.subTest(name=same):
                self.assertRejected(UNIQUE, "organisation", name=same)

    def test_time_zone_must_exist(self):
        self.assertRejected(FOREIGN_KEY, "organisation", time_zone_id=999999)

    def test_privacy_contact_email_format(self):
        for bad in BAD_EMAILS:
            with self.subTest(email=bad):
                self.assertRejected(CHECK, "organisation", privacy_contact_email=bad)

    def test_active_is_0_or_1_and_created_at_is_a_real_date(self):
        self.assertRejected(CHECK, "organisation", active=2)
        for bad in BAD_DATES:
            with self.subTest(created_at=bad):
                self.assertRejected(CHECK, "organisation", created_at=bad)


# ====================================================================== user
class TestUser(DatabaseRulesTestCase):
    def test_required_fields(self):
        self.assertRequired("user", ["organisation_id", "name", "email", "password_hash", "role", "active",
                                     "must_change_password", "mobile", "created_at"])

    def test_organisation_must_exist(self):
        self.assertRejected(FOREIGN_KEY, "user", organisation_id=999999)

    def test_email_and_mobile_are_unique_across_the_whole_platform(self):
        email, mobile = self.row("user")["email"], self.row("user")["mobile"]
        self.add("user", email=email, mobile=mobile)
        self.assertRejected(UNIQUE, "user", organisation_id=self.org_b, email=email)
        self.assertRejected(UNIQUE, "user", organisation_id=self.org_b, mobile=mobile)

    def test_role_is_admin_or_teacher(self):
        for bad in ["owner", "Admin", "student", ""]:
            with self.subTest(role=bad):
                self.assertRejected(CHECK, "user", role=bad)

    def test_yes_no_fields_and_created_at(self):
        self.assertRejected(CHECK, "user", active=2)
        self.assertRejected(CHECK, "user", must_change_password=-1)
        self.assertRejected(CHECK, "user", created_at="2026-02-30")

    def test_email_format(self):
        for bad in BAD_EMAILS:
            with self.subTest(email=bad):
                self.assertRejected(CHECK, "user", email=bad)

    def test_mobile_is_in_international_e164_format(self):
        for bad in BAD_MOBILES:
            with self.subTest(mobile=bad):
                self.assertRejected(CHECK, "user", mobile=bad)

    def test_only_one_active_admin_per_organisation(self):
        self.assertRejected(UNIQUE, "user", role="admin")
        self.assertSqlRejected(UNIQUE, "UPDATE user SET role = 'admin' WHERE id = :id", {"id": self.teacher_a})
        # Inactive old admins are kept, and other organisations have their own admin.
        self.add("user", role="admin", active=0)
        self.add("user", role="admin", organisation_id=self.org_b)


# ====================================================================== student
class TestStudent(DatabaseRulesTestCase):
    def test_required_fields(self):
        self.assertRequired("student", ["organisation_id", "name", "mobile", "email", "nationality", "active",
                                        "created_at"])

    def test_organisation_and_nationality_must_exist(self):
        self.assertRejected(FOREIGN_KEY, "student", organisation_id=999999)
        self.assertRejected(FOREIGN_KEY, "student", nationality=999999)

    def test_mobile_and_email_are_unique_within_an_organisation(self):
        self.assertRejected(UNIQUE, "student", mobile="+353861111111")
        self.assertRejected(UNIQUE, "student", email="aoife@x.test")

    def test_same_mobile_and_email_are_allowed_in_another_organisation(self):
        self.add("student", organisation_id=self.org_b, mobile="+353861111111", email="aoife@x.test")

    def test_email_format(self):
        for bad in BAD_EMAILS:
            with self.subTest(email=bad):
                self.assertRejected(CHECK, "student", email=bad)

    def test_mobile_is_in_international_e164_format(self):
        for bad in BAD_MOBILES:
            with self.subTest(mobile=bad):
                self.assertRejected(CHECK, "student", mobile=bad)

    def test_active_is_0_or_1_and_created_at_is_a_real_date(self):
        self.assertRejected(CHECK, "student", active=2)
        self.assertRejected(CHECK, "student", created_at="05/01/2026")


# ====================================================================== class
class TestClass(DatabaseRulesTestCase):
    def test_required_fields(self):
        self.assertRequired("class", [
            "organisation_id", "teacher_id", "name", "description", "class_type", "start_time",
            "duration_minutes", "first_date", "late_after_minutes", "qr_checkin_enabled",
            "checkin_opens_before_minutes", "checkin_closes_after_minutes", "active", "created_at"])

    def test_links_must_exist(self):
        self.assertRejected(FOREIGN_KEY, "class", organisation_id=999999)
        self.assertRejected(FOREIGN_KEY, "class", teacher_id=999999)
        self.assertRejected(FOREIGN_KEY, "class", co_teacher_id=999999)

    def test_teacher_and_co_teacher_must_be_in_the_same_organisation(self):
        self.assertRejected(FOREIGN_KEY, "class", teacher_id=self.teacher_b)
        self.assertRejected(FOREIGN_KEY, "class", co_teacher_id=self.teacher_b)
        self.add("class", co_teacher_id=self.teacher_a2)  # a co-teacher from the same organisation is fine

    def test_co_teacher_is_not_the_teacher(self):
        self.assertRejected(CHECK, "class", co_teacher_id=self.teacher_a)

    def test_class_type_is_weekly_or_one_off(self):
        for bad in ["monthly", "Weekly", "oneoff", ""]:
            with self.subTest(class_type=bad):
                self.assertRejected(CHECK, "class", class_type=bad)

    def test_weekday_is_1_to_7(self):
        self.assertRejected(CHECK, "class", weekday=0)
        self.assertRejected(CHECK, "class", weekday=8)

    def test_weekday_is_required_for_weekly_and_empty_for_one_off(self):
        self.assertRejected(CHECK, "class", class_type="weekly", weekday=None)
        self.assertRejected(CHECK, "class", class_type="one-off", weekday=1)
        self.add("class", class_type="one-off", weekday=None)

    def test_weekday_matches_the_first_date(self):
        self.assertRejected(CHECK, "class", first_date="2026-01-05", weekday=2)  # 5 Jan 2026 is a Monday
        self.add("class", first_date="2026-01-11", weekday=7)                    # Sunday is 7

    def test_start_time_is_a_real_time_written_hh_mm(self):
        for bad in ["25:00", "9:00", "19:00:00", "7pm"]:
            with self.subTest(start_time=bad):
                self.assertRejected(CHECK, "class", start_time=bad)

    def test_number_limits(self):
        self.assertRejected(CHECK, "class", duration_minutes=0)
        self.assertRejected(CHECK, "class", late_after_minutes=-1)
        self.assertRejected(CHECK, "class", checkin_opens_before_minutes=-1)
        self.assertRejected(CHECK, "class", checkin_closes_after_minutes=-1)

    def test_yes_no_fields(self):
        self.assertRejected(CHECK, "class", qr_checkin_enabled=2)
        self.assertRejected(CHECK, "class", active=2)

    def test_dates_are_real_dates(self):
        for bad in BAD_DATES:
            with self.subTest(date=bad):
                self.assertRejected(CHECK, "class", first_date=bad, weekday=1)
                self.assertRejected(CHECK, "class", end_date=bad)
        self.assertRejected(CHECK, "class", created_at="2026-1-1")

    def test_end_date_is_not_before_the_first_date(self):
        self.assertRejected(CHECK, "class", first_date="2026-01-05", end_date="2026-01-04")

    def test_one_off_end_date_is_empty_or_the_first_date(self):
        self.assertRejected(CHECK, "class", class_type="one-off", weekday=None, end_date="2026-01-12")
        self.add("class", class_type="one-off", weekday=None, end_date="2026-01-05")


# ====================================================================== enrolment
class TestEnrolment(DatabaseRulesTestCase):
    def test_required_fields(self):
        self.assertRequired("enrolment", ["organisation_id", "class_id", "student_id", "start_date"])

    def test_links_must_exist(self):
        self.assertRejected(FOREIGN_KEY, "enrolment", class_id=999999)
        self.assertRejected(FOREIGN_KEY, "enrolment", student_id=999999)

    def test_class_and_student_must_be_in_the_same_organisation(self):
        self.assertRejected(FOREIGN_KEY, "enrolment", class_id=self.class_b)
        self.assertRejected(FOREIGN_KEY, "enrolment", student_id=self.student_b)

    def test_dates_are_real_and_end_is_not_before_start(self):
        self.assertRejected(CHECK, "enrolment", start_date="2026-02-30")
        self.assertRejected(CHECK, "enrolment", end_date="5 Jan")
        self.assertRejected(CHECK, "enrolment", start_date="2026-01-12", end_date="2026-01-05")

    def test_only_one_open_enrolment_per_student_per_class(self):
        self.add("enrolment")
        self.assertRejected(UNIQUE, "enrolment", start_date="2026-01-12")

    def test_a_student_can_leave_and_rejoin(self):
        self.add("enrolment", end_date="2026-01-12")  # ended
        self.add("enrolment", start_date="2026-02-02")  # rejoined


# ====================================================================== session
class TestSession(DatabaseRulesTestCase):
    def test_required_fields(self):
        self.assertRequired("session", ["organisation_id", "class_id", "date", "starts_at", "status"])

    def test_class_must_exist_and_be_in_the_same_organisation(self):
        self.assertRejected(FOREIGN_KEY, "session", class_id=999999)
        self.assertRejected(FOREIGN_KEY, "session", class_id=self.class_b)

    def test_status_is_scheduled_or_cancelled(self):
        for bad in ["done", "Cancelled", ""]:
            with self.subTest(status=bad):
                self.assertRejected(CHECK, "session", status=bad)

    def test_date_and_starts_at_formats(self):
        self.assertRejected(CHECK, "session", date="2026-1-12")
        for bad in ["2026-01-12T19:00", "2026-01-12 19:00:00", "2026-01-12"]:
            with self.subTest(starts_at=bad):
                self.assertRejected(CHECK, "session", starts_at=bad)

    def test_one_session_per_class_per_date(self):
        self.assertRejected(UNIQUE, "session", date="2026-01-05", starts_at="2026-01-05 19:00")

    def test_qr_token_is_never_repeated(self):
        self.add("session", qr_token="token-1")
        self.assertRejected(UNIQUE, "session", date="2026-01-19", starts_at="2026-01-19 19:00", qr_token="token-1")


class TestSessionDateTriggers(DatabaseRulesTestCase):
    """The triggers check the date of every new or changed session against its class."""

    def test_not_before_the_class_first_date(self):
        self.assertRejected("before the first date", "session", date="2025-12-29", starts_at="2025-12-29 19:00")

    def test_not_after_the_class_end_date(self):
        ended = self.add("class", end_date="2026-01-19")
        self.assertRejected("after the end date", "session", class_id=ended, date="2026-01-26",
                            starts_at="2026-01-26 19:00")

    def test_on_the_weekday_of_a_weekly_class(self):
        self.assertRejected("not on the weekday", "session", date="2026-01-13", starts_at="2026-01-13 19:00")

    def test_a_one_off_class_only_on_its_first_date(self):
        once = self.add("class", class_type="one-off", weekday=None, first_date="2026-02-04")
        self.add("session", class_id=once, date="2026-02-04", starts_at="2026-02-04 19:00")
        self.assertRejected("only have a session on its first date", "session", class_id=once,
                            date="2026-02-11", starts_at="2026-02-11 19:00")

    def test_changing_a_session_date_is_checked_too(self):
        self.assertSqlRejected("not on the weekday", "UPDATE session SET date = :d WHERE id = :id",
                               {"d": "2026-01-06", "id": self.session_a})
        self.assertSqlRejected("before the first date", "UPDATE session SET date = :d WHERE id = :id",
                               {"d": "2025-12-29", "id": self.session_a})


# ====================================================================== attendance
class TestAttendance(DatabaseRulesTestCase):
    def test_required_fields(self):
        self.assertRequired("attendance", ["organisation_id", "session_id", "status", "source", "enrolled",
                                           "recorded_at"])

    def test_links_must_exist(self):
        self.assertRejected(FOREIGN_KEY, "attendance", session_id=999999)
        self.assertRejected(FOREIGN_KEY, "attendance", student_id=999999)
        self.assertRejected(FOREIGN_KEY, "attendance", recorded_by_user_id=999999)

    def test_session_student_and_teacher_must_be_in_the_same_organisation(self):
        self.assertRejected(FOREIGN_KEY, "attendance", session_id=self.session_b)
        self.assertRejected(FOREIGN_KEY, "attendance", student_id=self.student_b)
        self.assertRejected(FOREIGN_KEY, "attendance", recorded_by_user_id=self.teacher_b)

    def test_allowed_values(self):
        for bad in ["maybe", "Present", ""]:
            with self.subTest(status=bad):
                self.assertRejected(CHECK, "attendance", status=bad)
        self.assertRejected(CHECK, "attendance", source="admin")
        self.assertRejected(CHECK, "attendance", enrolled=2)

    def test_recorded_at_is_a_real_date_time(self):
        for bad in ["2026-01-05T19:05", "2026-01-05 19:05:00", "2026-01-05"]:
            with self.subTest(recorded_at=bad):
                self.assertRejected(CHECK, "attendance", recorded_at=bad)

    def test_a_teacher_record_must_say_which_teacher(self):
        self.assertRejected(CHECK, "attendance", source="teacher", recorded_by_user_id=None)

    def test_a_self_check_in_must_have_a_mobile_in_e164_format(self):
        self_checkin = dict(source="self", recorded_by_user_id=None, student_id=None, submitted_name="Someone")
        self.assertRejected(CHECK, "attendance", submitted_mobile=None, **self_checkin)
        for bad in BAD_MOBILES:
            with self.subTest(mobile=bad):
                self.assertRejected(CHECK, "attendance", submitted_mobile=bad, **self_checkin)

    def test_only_a_self_check_in_can_be_rejected(self):
        self.assertRejected(CHECK, "attendance", status="rejected", source="teacher")
        self.add("attendance", status="rejected", source="self", recorded_by_user_id=None, student_id=None,
                 submitted_mobile="+447700900555")

    def test_one_record_per_student_per_session(self):
        self.add("attendance")
        self.assertRejected(UNIQUE, "attendance", status="late")

    def test_one_qr_check_in_per_mobile_per_session(self):
        self_checkin = dict(source="self", recorded_by_user_id=None, student_id=None,
                            submitted_mobile="+447700900555")
        self.add("attendance", **self_checkin)
        self.assertRejected(UNIQUE, "attendance", **self_checkin)

    def test_several_unknown_people_can_check_in_to_one_session(self):
        for mobile in ["+447700900001", "+447700900002"]:
            self.add("attendance", source="self", recorded_by_user_id=None, student_id=None,
                     submitted_mobile=mobile)


# ====================================================================== audit_log
class TestAuditLog(DatabaseRulesTestCase):
    def test_required_fields(self):
        self.assertRequired("audit_log", ["organisation_id", "action", "timestamp"])

    def test_links_must_exist(self):
        for column in ["organisation_id", "user_id", "platform_owner_id", "class_id", "session_id",
                       "attendance_id", "student_id"]:
            with self.subTest(column=column):
                over = {column: 999999}
                if column == "platform_owner_id":
                    over["user_id"] = None
                self.assertRejected(FOREIGN_KEY, "audit_log", **over)

    def test_everything_it_points_to_is_in_the_same_organisation(self):
        attendance_b = self.add("attendance", organisation_id=self.org_b, session_id=self.session_b,
                                student_id=self.student_b, recorded_by_user_id=self.teacher_b)
        for column, other_org_id in [("user_id", self.teacher_b), ("class_id", self.class_b),
                                     ("session_id", self.session_b), ("student_id", self.student_b),
                                     ("attendance_id", attendance_b)]:
            with self.subTest(column=column):
                self.assertRejected(FOREIGN_KEY, "audit_log", **{column: other_org_id})

    def test_not_done_by_a_user_and_the_platform_owner_at_once(self):
        self.assertRejected(CHECK, "audit_log", user_id=self.teacher_a, platform_owner_id=1)
        self.add("audit_log", user_id=None, platform_owner_id=1)

    def test_action_is_1_to_60_characters(self):
        self.assertRejected(CHECK, "audit_log", action="")
        self.assertRejected(CHECK, "audit_log", action="x" * 61)
        self.add("audit_log", action="x" * 60)

    def test_timestamp_is_a_real_date_time_with_seconds(self):
        for bad in ["2026-01-05 19:05", "2026-01-05T19:05:00", "yesterday"]:
            with self.subTest(timestamp=bad):
                self.assertRejected(CHECK, "audit_log", timestamp=bad)


# ====================================================================== the delete rule (RESTRICT)
class TestDeleteIsBlockedWhileRecordsPointAtIt(DatabaseRulesTestCase):
    """Every link is ON DELETE RESTRICT: a record that others point to cannot be deleted.
    (The app itself never deletes; it marks records inactive, ended, cancelled or rejected.)"""

    def assertDeleteBlocked(self, sql, record_id):
        self.assertSqlRejected(FOREIGN_KEY, sql, {"id": record_id})

    def test_organisation_with_users_and_classes(self):
        self.assertDeleteBlocked("DELETE FROM organisation WHERE id = :id", self.org_a)

    def test_teacher_with_classes(self):
        self.assertDeleteBlocked("DELETE FROM user WHERE id = :id", self.teacher_a)

    def test_class_with_sessions(self):
        self.assertDeleteBlocked("DELETE FROM class WHERE id = :id", self.class_a)

    def test_student_with_enrolments(self):
        self.add("enrolment")
        self.assertDeleteBlocked("DELETE FROM student WHERE id = :id", self.student_a)

    def test_session_with_attendance(self):
        self.add("attendance")
        self.assertDeleteBlocked("DELETE FROM session WHERE id = :id", self.session_a)

    def test_attendance_named_in_the_audit_log(self):
        attendance = self.add("attendance")
        self.add("audit_log", attendance_id=attendance)
        self.assertDeleteBlocked("DELETE FROM attendance WHERE id = :id", attendance)

    def test_platform_owner_named_in_the_audit_log(self):
        self.add("audit_log", user_id=None, platform_owner_id=1)
        self.assertDeleteBlocked("DELETE FROM platform_owner WHERE id = :id", 1)

    def test_country_used_as_a_nationality(self):
        self.assertDeleteBlocked("DELETE FROM country WHERE id = :id", self.ie)

    def test_time_zone_used_by_an_organisation(self):
        self.assertDeleteBlocked("DELETE FROM time_zone WHERE id = :id", self.tz)

    def test_records_nothing_points_to_can_be_deleted(self):
        """Shows RESTRICT only blocks deletes while links exist; 'never delete' is the app's job."""
        spare = self.add("student")
        self.con.execute("DELETE FROM student WHERE id = :id", {"id": spare})


if __name__ == "__main__":
    unittest.main()
