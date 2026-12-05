# Project rules for AI coding agents

This file tells any AI coding agent (Cursor, GitHub Copilot, Gemini CLI, Claude Code and others) how to work on this project. Read it before making changes, and follow it every time.

## About this project

- **What the app does, in a few sentences:**
Presently is a multi-tenant attendance tracker for charity schools and NGO type organisations. Flask + SQLite. Platform owner → one admin per organisation → teachers or organisers → weekly recurring classes or events, with optional QR self check-in. The app records attendance at classes or other events. A teacher / organiser can tap a student / attendee from a list or a student / attendee chekcs in via a QR code that goes to a form. The app is designed to be flexible and allow for different types of organisation. Some will be charity schools that record student attendance, others will be NGOs that record meeting or event attendance. For this reason a class / teacher / student can also be referred to as event / organiser / attendee. When the platform owner creates an organisation, have fields that allow for storing and displaying class / teacher / student entity labels i.e. how an organisation refers to their entities. These labels will be displayed when in use by a specific organisation. 

- **The main things (entities) the app stores:**
| Role | Login | Can do |
|---|---|---|
| Platform owner | `/platform/login` | Create/edit organisations (name, time zone, privacy contact, active), create the single admin, reset or replace the admin. Sees counts only, never student data. |
| Organisation | none | The organisation using the app for attendance tracking |
| Admin (one per organisation) | `/login` | Everything a teacher (aka organiser) can do across all org classes, plus add/deactivate/reset teachers, reassign class owners, org-wide audit log. |
| Teacher (aka organiser) | `/login` | Create own classes, create/import students, see all students in the org, record attendance in own classes. |
| Student (aka Attendee) | none | Optional QR self check-in only. |

- **How they connect:** 
The platform owner creates organisations. Organisations host classes or events. Teachers (or organisers) record student (or attendee) attendance for each class (or event), or there can be a self check-in option via a QR code leading to a form. A student (or attendee) attends classes (or events).

- **The full data model lives in:** `docs/data-model.md`. Treat it as the source of truth. If the code and that file disagree, stop and ask me.

### Decisions I have made

| Decision | What I chose | Why |
|---|---|---|
| Deleting a student | RESTRICT | Historical data need to be kept for reporting. Mark the student record inactive. |
| Deleting a class that has students | RESTRICT | Historical data need to be kept for reporting. Mark the class record inactive. |
| Deleting a teacher that has classes | RESTRICT | Historical data need to be kept for reporting. Mark the teacher record inactive. |
| Deleting an organisation | RESTRICT | Historical data need to be kept for reporting. Mark the organisation record inactive. |
| What defines the platform owner | One person who runs the whole platform and creates organisations | The app requires an overall owner user for a multi-tenant style platform. |
| What defines a user | One admin or teacher (organiser) who logs in to one organisation | This hierarchy fits each organisation in a multi-tenant app. Admins and teachers share one table and are differentiated by `role`. |
| What defines a label set | Label sets are "Class / Teacher / Student" and "Event / Organiser / Attendee" | This structure fits a school that runs classes and any other organisation that runs regular meetings or events. The platform owner chooses a label set when creating an organisation. |
| Student.Nationality field required | Yes, as a link (FOREIGN KEY) to the `country` table | Required for reporting on nationality data. |
| Student.Active field required | Yes | Required for making students inactive when they finish. |
| Student.Email field required | Yes, unique per organisation | Mandatory for every student. |
| Students in more than one organisation | A separate student record in each organisation. No join table | Nothing is shared between organisations. |
| Student mobile and email uniqueness | Unique per organisation; the same mobile or email can exist in different organisations | A student has a separate record in each organisation. |
| User (admin / teacher) mobile | Required, unique across the platform | A user can only be in one organisation. |
| Admins per organisation | Only one active admin per organisation | Each organisation has a single admin. |
| Country table | Filled with all countries. A country is never deleted (RESTRICT) | The list of nationalities a student is chosen from, shared by all organisations. |
| Organisation time zone | Must be one of the official time zone names in a `time_zone` table, filled with all official names. Like every other table, `time_zone` has an INTEGER `id`, and the organisation stores that id in `time_zone_id`. Deleting a time zone: RESTRICT | SQLite cannot check a time zone name by itself, so a typo would break session times. |
| Organisation name uniqueness | Unique, not case sensitive | "St Brigid's" and "st brigid's" are the same organisation. |
| Email addresses (all email fields) | Stored in lowercase and checked for a basic email format | Emails must be consistent and correctly formed. |
| Records in the same organisation | Enrolments, sessions, attendance records and audit log entries store their organisation, and the database checks that every class, student, session, user and attendance record they point to belongs to that same organisation | Data from one organisation must never be mixed with another's. |
| Class.Description field required | Yes | Used to describe a specific class. |
| Class.Weekday field required | Required for weekly classes, empty for one-off classes. Must match the day of the week of the class's first date | Used only for recurring classes. |
| Class.End_date for a one-off class | Empty, or the same as the first date | A one-off class runs only on its first date. |
| Session dates | A database trigger checks every new or changed session: on or after the class's first date, not after its end date, on the class's weekday for a weekly class, and on the first date for a one-off class. Existing sessions are not re-checked if the class's dates change later | A session must fit the class it belongs to. |
| Attendance.Submitted_mobile field required | Yes, when the source is a QR self check-in. A mobile can check in only once per session | A student is now identified by mobile. |
| Rejected QR check-ins | Attendance status can be "rejected", only for QR self check-ins. Rejected check-ins are kept | Attendance records are never deleted, so a declined check-in needs its own status. |
| Attendance.Recorded_by for teacher-recorded attendance | Required: the id of the teacher who recorded it | Shows who recorded the attendance. |
| Can a student leave and rejoin a class | Yes | A student may leave due to getting a temporary job for example, but rejoin when the job ends. |
| Taking a student out of a class | The enrolment is kept and marked ended, never deleted | Historical data need to be kept for reporting. |
| Cancelling a session | The session is kept and marked cancelled | Historical data need to be kept for reporting. |
| Deleting attendance records | Never deleted, only corrected | Historical data need to be kept for reporting. |
| Logging in: how to handle users in multiple organisations | A user can only be in one organisation, so email login addresses must be unique across the platform. | A user can only be part of one organisations. They can be in other organisations but must use a different email address. |
| Keep existing audit log | Yes, as the `audit_log` table. Entries are never deleted. It also records the student an action was about (`student_id`) | Necessary for audit trail and bug fixing. Data need to be kept for historical auditing and reporting. |
| Who enforces "never deleted" | The app. The database's RESTRICT rule only blocks a delete while other records point to the record; the app offers no way to delete records, only to mark them inactive, ended, cancelled, rejected or corrected | Leave it to the app. |
| Keep existing created dates | Yes | The app must record when each organisation, user, student and class was created. |
| Store label plurals for page headings| Yes | Plural labels are required e.g. "Students" and "Attendees". |
| Mobile phone number format| international E.164 format | Mobile phone numbers are stored in the E.164 international format. |
| Database library | The app uses SQLAlchemy (Flask-SQLAlchemy) to read and write data. The numbered SQL files in `schema/` are the only thing that builds or changes the database. Alembic is retired | Some rules (the session-date triggers, "one active admin", "one open enrolment", same-organisation links, email and mobile format checks) cannot be built from SQLAlchemy models, so the SQL files must be in charge. |


## Technology

- Python with **Flask** for the web app, **SQLite** for the database. Use SQLite syntax, never MySQL or PostgreSQL syntax (for example `AUTOINCREMENT`, never `AUTO_INCREMENT`).
- Use **SQLAlchemy** (through Flask-SQLAlchemy) to read and write data. SQLAlchemy never creates or changes tables: no `db.create_all()` and no Alembic / Flask-Migrate. The SQLAlchemy model classes must match the tables in the `schema/` files.
- Keep things simple enough that a beginner can read them.

## Database rules

1. **The schema lives in numbered migration files:** `schema/001_initial.sql`, `schema/002_description.sql` and so on. They are applied in order with `python tools/migrate.py app.db`. This is the only way the database is built or changed.
2. **Never edit a migration that has already been applied.** To change the database, add a new numbered file. Never "fix" things by deleting the database.
3. **Every database connection must run `PRAGMA foreign_keys = ON`.** This is done in one place, the connection listener in `app/extensions.py`, which runs for every SQLAlchemy connection. Every part of the app must use SQLAlchemy's `db` from that file, never open its own connection. SQLite ignores foreign keys without it.
4. **Only parameterised queries.** Use SQLAlchemy's query methods, which pass values safely, for example `db.session.get(Student, student_id)`. If raw SQL is needed, use `text()` with named placeholders, for example `db.session.execute(text("SELECT * FROM student WHERE id = :id"), {"id": student_id})`. Never build SQL with f-strings, `.format()`, `%` or `+`.
5. **Constraints belong in the database:** `NOT NULL` for required fields, `UNIQUE` for things that must never repeat, `CHECK` for allowed values and limits, `FOREIGN KEY` for every relationship.
6. **Never choose an `ON DELETE` behaviour by yourself.** Whether deleting a parent row blocks (`RESTRICT`), deletes its children (`CASCADE`) or empties the link (`SET NULL`) is a business decision. Ask me, then record my answer and the reason in `docs/data-model.md`.
7. **The database is the app's memory.** Do not store app data in Python lists, dictionaries or global variables. Data must still be there after the app is stopped and started again.
8. Database files (`*.db`) are never committed to Git. Make sure `.gitignore` contains `*.db`.

## Web app rules

- If something is asked for someting that does not exist, return a **404 Not Found** page, never a crash (500).
- If the database rejects data (a constraint fails), show the user a friendly message and keep them on the form. Do not show a Python error page.
- **No secrets in code.** Passwords, API keys and secret keys come from environment variables (for example `os.environ["SECRET_KEY"]`), never typed into a `.py` file.

## Tests

- Write tests with Python's built-in `unittest` (they must also run under `pytest`).
- For every constraint, write a test that tries to put **bad data** in and checks it is **rejected**: a duplicate, a value the CHECK rule forbids, a missing required field, a row pointing at something that does not exist, and the delete rule in action.
- Write one test that proves data survives closing and reopening the database file.
- Tests must use a temporary database, never the real `app.db`.
- Tests build that temporary database by applying the `schema/` files (as `tools/migrate.py` does), never with `db.create_all()`, so they test the real rules.

## How to work with me

- Change only what I asked for. Do not rewrite files I did not mention.
- Explain what you did in plain English. I am not a professional developer.
- **At the end of every reply, list any decision you made that I did not specify** (names, types, limits, delete behaviour, libraries, anything). Use the heading "Decisions I made that you did not specify". If there were none, say so.
