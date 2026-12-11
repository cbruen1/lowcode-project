# AI-usage log: Presently App

This log is a graded part of CA2. It feeds the AI Fluency declaration (Delegation, Description, Discernment, Diligence). Add an entry every time AI does something meaningful for your project, including the times it got things wrong. Paste prompts **exactly** as you typed them.

## Tools I used

| Tool | Version or plan | What I used it for |
|---|---|---|
| Claude Code | Paid / Opus 5.5 | Schema, data layer, middle tier, front end, tests |

## Log entries

Copy the block below for each entry.

---

### Entry [N]: [short title]

- **Date:** [YYYY-MM-DD]
- **Tool:** [tool and model, if shown]
- **Task (why I used AI here):** [what you delegated, and why you chose AI for it]
- **Prompt (verbatim):**

  ```text
  [paste the exact prompt]
  ```

- **What it produced:** [files changed or created, in one or two lines]
- **Decision:** Accepted / Modified / Rejected
- **Why:** [what made you accept, change or throw it away]
- **What I checked:** [how you verified it: read it field by field, ran tools/check_db.py, ran the tests, restarted the app ...]
- **Decisions the AI made that I did not specify:** [paste the answer to prompt 05, or "none"]
- **Commit:** [the commit message or hash where this landed]

---

### Entry 1: Interview me to design the data model

- **Date:** 2026-11-12
- **Tool:** Claude Code (Claude Opus 5.5)
- **Task (why I used AI here):** Turning my paper sketch into a full data model. I had the AI interview me one question at a time, so that I thought through every detail (what is required, what must never repeat, allowed values, links, what happens on delete) while all the decisions stayed mine. It then drafted `docs/data-model.md` from my answers.
- **Prompt (verbatim):**

  ```text
  You are helping me design the data model for my app. I am not a professional developer. Read AGENTS.md first.

  My app: 
  Presently ia a multi-tenant attendance tracker for charity schools and NGO type organisations. It records attendance at classes or other events. The app is designed to be flexible and allow for different types of organisation. Some will be charity schools that record student attendance, others will be NGOs that record meeting or event attendance. For this reason a class / teacher / student can also be referred to as event / organiser / attendee. When the platform owner creates an organisation, have fields that allow for storing class / teacher / student entity labels i.e. how an organisation refers to their entities. These labels will be displayed when in use by specific organisations. 

  My paper sketch has these things in it: 
  - Platform Owner: the owner of the platform that creates and manages organisations
  - Organisation: the organisation whose attendance at classes (or events) is being recorded. 
  - Admin: the administrator of an organisation.
  - Teacher: the teacher teaching the class (or organiser hosting the event). 
  - Student: student (or attendee) that attands the class (or event).
  - Class: a one off or a weekly class (or event) for which attendance is recorded. 

  Interview me about my data. Rules:
  - Ask ONE question at a time and wait for my answer.
  - Use plain English, no jargon. If you must use a database word, explain it in brackets.
  - Ask about: what each thing is, which details are required, what must never be duplicated,
    which values are only allowed from a fixed list or within limits, how the things connect,
    and what should happen to connected records when something is deleted.
  - Do NOT write any code, SQL or schema.
  - Do NOT decide anything for me. If I am unsure, give me the options and what each means.
  - Stop after about 10 questions.

  When the interview is finished, draft docs/data-model.md using the template already in that
  file. Fill in the tables, the relationships, the delete rule section (with MY reason in my
  words) and a Mermaid erDiagram. Mark anything you guessed with "(GUESS: please check)".
  Then list any decision you made that I did not specify.
  ```

- **What it produced:** An 11-question interview, then a draft `docs/data-model.md`: eight tables with fields, rules and examples, the relationships, the delete rule (RESTRICT, with my reason in my words), a Mermaid diagram, and a "Still to decide" list. Every guess was marked "(GUESS: please check)".
- **Decision:** Modified
- **Why:** The draft recorded my answers correctly, but it had guesses to check and open questions to settle. Over several rounds of my own edits and AI reviews on 29 Nov I changed a lot:
  - added `country` and `time_zone` tables and the audit log
  - made student email required
  - tried a student/organisation join table, then went back to a separate student record in each organisation
  - made enrolments, attendance and the audit log store their organisation, so the database checks they belong together
  - added a "rejected" attendance status and session-date triggers
  - stored emails in lowercase, and made organisation names not case sensitive
- **What I checked:** I read the draft and fixed or confirmed every "(GUESS: please check)". I asked Claude to review the updated model four more times, and answered each list of issues it raised. AGENTS.md was updated so it matches the model.
- **Decisions the AI made that I did not specify:**
  - Platform owner table: copied its fields from the current app, since the interview didn't cover it (marked as a guess).
  - Admins and teachers in one table called `user`, told apart by `role` (marked as a guess).
  - Role and source words: `admin` / `teacher` for role and `teacher` / `self` for source; the old app said "tutor".
  - Table and field names, e.g. `co_teacher_id`, `class_label`, `submitted_mobile`, `start_date`.
  - Student nationality optional, active required, new students start active (marked as a guess).
  - Class description, weekday and end date required, with a note that a one-off class may not need some of them (marked as a guess).
  - Enrolment start date added, so that "marked ended" has a matching start (marked as a guess).
  - One enrolment at a time; whether a student can rejoin later left as an open question (marked as a guess).
  - QR check-in asks for a mobile number instead of an email (marked as a guess).
  - Ready-made label sets: only the two I mentioned (marked as a guess).
  - Dates as `YYYY-MM-DD`, times as `HH:MM`, yes/no settings as 1 or 0, UTC for exact times.
  - Audit log, created dates, plural labels and login across organisations listed under "Still to decide".
  - Made-up example values.
- **Commit:** `675b783 Add data model (written before generating the schema)`


### Entry 2: Generate the initial schema

- **Date:** 2026-11-19
- **Tool:** Claude Opus 5.5
- **Task (why I used AI here):** turning my finished `docs/data-model.md` into SQL. 
- **Prompt (verbatim):**

```text
Read docs/data-model.md and AGENTS.md.

Create ONE file, schema/001_initial.sql, that builds exactly the tables, fields and rules in docs/data-model.md, using SQLite syntax.
- Do not change any other file.
- Do not add tables or fields I did not list.
- Use the delete rule I wrote in docs/data-model.md. If it is missing, STOP and ask me.
- Store dates as TEXT in YYYY-MM-DD form.
- Put a short comment on each line that has a rule (NOT NULL, UNIQUE, CHECK, REFERENCES).

After the file, explain each constraint in one line of plain English.
Then list any decision you made that I did not specify.
```

- **What it produced:** `schema/001_initial.sql` with eleven tables (time_zone, country, platform_owner, organisation, user, student, class, enrolment, session, attendance, audit_log).
- **Decision:** Modified
- **Why:** Added integer primary key to time_zone table that was excluded, it used the name as the primary key however an integer primary key is best practice.
- **What I checked:** read the SQL field by field against my data model (checklist in the lab guide), ran `python tools/migrate.py app.db`, Claude ran tests against a temporary database.
- **Decisions the AI made that I did not specify:** 
- RESTRICT for the links your list doesn't name: sessions (from attendance and the audit log), attendance (from the audit log) and the platform owner (from the audit log). I based this on "Cancelling a session: kept" and "the audit log … RESTRICT also applies to every link".
- Both kinds of link: where data-model.md lists a simple link and a "same organisation" link on the same field, I wrote both, so the file matches your list exactly. The simple ones are technically covered by the "same organisation" ones.
- time_zone.name NOT NULL: I wrote this explicitly, because an SQLite text primary key otherwise allows an empty value.
- The exact SQL for each format rule: mobile is 8 to 16 characters in total; email uses GLOB '?*.?*' after the @; the audit timestamp uses datetime().
- No defaults where you gave none: user active, must_change_password, session status and every created_at. The app must supply these values.
- Names:
    the two "only one" rules: one_active_admin_per_organisation and one_open_enrolment_per_student_per_class
    the triggers: session_date_fits_class_on_insert and _on_update
    the four trigger error messages
- Plain INTEGER PRIMARY KEY: I didn't use AUTOINCREMENT, which isn't needed since rows are never deleted.
- No STRICT tables: SQLite will still accept, for example, text in a number column wherever no CHECK rule catches it.
- Upper and lower case in names: the organisation name rule only treats A–Z as the same in upper and lower case, not accented letters.
- Error messages: SQLite's error text includes my comments (you can see this in the test output). Prompt 03's friendly messages should hide this from users.
- **Commit:** `a0145ac Add initial schema from data model`

### Entry 3: Add unique id field to time_zone table that was previously omitted.

- **Date:** 2026-11-23
- **Tool:** Claude Opus 5.5
- **Task (why I used AI here):** Added a new id field to a table and linked this field as a foreign key to another table. 
- **Prompt (verbatim):**

  ```text
  To maintain consistency with the other database tables, the time_zone table should have a field called id of type INTEGER that acts as the unique identifier. The time_zone foreign key in the organisation table should point to this id field rather than the name field. Create a database migration to make this change. Update the docs/data-model.md file and any other files that are relevant.
  ```

- **What it produced:** Created a new migration file 004_time_zone_integer_id.sql with the changes required to add the new field.
- **Decision:** Accepted 
- **Why:** Claude tested the changes made and everything worked so decided to accept the change.
- **What I checked:** Ran a set of tests in Claude
- **Decisions the AI made that I did not specify:**
  - Which files to commit: I left out README.md and prompts/01-interview-me.md, because they hold your own edits that aren't part of this change.
  - Commit message: the wording is mine. I included the AGENTS.md SQLAlchemy decision in the same commit, because it was in the same file.
- **Commit:** `Give time_zone an integer id and link organisation to it`

### Entry 4: Rewrite the app code to work with the new database schema

- **Date:** 2026-11-25
- **Tool:** Claude Opus 5.5
- **Task (why I used AI here):** This is the kind of task AI is very well suited for
- **Prompt (verbatim):**

  ```text
It's now time to update my app to work with the new database structure. Read AGENTS.md, docs/data-model.md and schema/001_initial.sql along with the other database migration files. Then look at how my app currently works, and make all the required changes to get my app working with the new database structure:
1. Create db.py with a get_connection() function that opens the database file (path from the environment variable DATABASE_PATH, default app.db), sets row_factory to sqlite3.Row, and runs PRAGMA foreign_keys = ON. Every database access in the app must use this function. Determine if this is a feasible approach with the existing app code. If not then say why.
2. In db.py, write simple functions to create, read, list, update and delete all the entities in the app. 
   Use ? placeholders for every value, e.g. conn.execute("SELECT * FROM loan WHERE id = ?", (loan_id,))
   Never build SQL with f-strings, .format(), % or +.
3. When something is not found, the function returns None and the route returns a 404 page.
4. When the database rejects data (sqlite3.IntegrityError), show a friendly message on the
   form instead of crashing.
5. Remove any Python lists or dictionaries that were holding app data.
6. Do not create or change tables: the schema is managed by tools/migrate.py.
7. Do not rewrite files or features I did not mention. Do not add new libraries unless they are specifically required. Ask me first.
8. Update all tests and make sure the tests pass when all the changes have been made.

When you are done, list every file you changed and what you changed in each, in plain English.
Then list any decision you made that I did not specify.
  ```

- **What it produced:** A full rewrite of the existing code to reflect the new database structure. 
- **Decision:** Modified
- **Why:** Part of the prompt clashed with my own project rules. Step 1 asked for a plain-sqlite3 `db.py`, but AGENTS.md says the app uses SQLAlchemy, and my data model says nothing is ever deleted, while step 2 asked for delete functions. Claude pointed this out and asked me before changing anything. I chose to keep SQLAlchemy (create, read, list and update live in `app/services.py`, with no delete functions), to keep the webhook counter in memory, and to include the new features from the data model: organisation labels, one-off classes, co-teachers and rejecting QR check-ins. Later fixes came from follow-up prompts: Docker could not start on the old database, and a review of staged files and leftover issues.
- **What I checked:** Claude ran the full test suite on a temporary database built from the `schema/` files (140 passed), then started the app on the real `app.db`: the login pages loaded, the 198 countries and 419 time zones were there, and an unknown check-in link gave a 404. I ran `docker compose up --build` myself, which showed the startup error that was then fixed. 
- **Decisions the AI made that I did not specify:**
  1. The default database file is `app.db` (it was `instance/attendance.db`).
  2. Inside the code, the classes/students section keeps its old name "tutor"; only the admin web addresses changed, to `/admin/teachers`.
  3. The class form defaults to a 120-minute length and marks late after 15 minutes, matching the schema defaults.
  4. A class's schedule is fixed once created. Type, weekday and first date can't change; end date (weekly classes only), start time and length can.
  5. Ending a class cancels its future sessions that have no attendance, sets its end date to today, and marks it inactive.
  6. Moving an end date earlier cancels the later sessions, and is refused if any of them has attendance. A cancelled session after the end date can't be restored.
  7. Making a student inactive also ends their open enrolments. Inactive students can't be enrolled.
  8. Accepting an unknown QR check-in asks for their email and nationality, because a student record requires both.
  9. In CSV import, nationality can be a country name ("Ireland") or a two-letter code ("IE").
  10. Mobiles are tidied before checking: spaces, dashes, dots and brackets are removed, and a leading 00 becomes +. Anything else not in +country-code format is refused.
  11. The privacy contact email is required when creating an organisation, because the schema says NOT NULL.
  12. The label set is chosen when an organisation is created, and all six labels can be edited later.
  13. A QR code link is created the first time someone opens the QR page for a session.
  14. The safety-net error page returns code 400 ("bad request").
  15. Enrolling and unenrolling are not written to the audit log (they weren't before either).
  16. The platform owner's counts show active records only.
  17. The check-in privacy notice says "name and mobile number".
- **Commit:** `928d181 Update the app to the new schema and retire Alembic` and `2402176 Update the tests for the new schema; build test databases from schema/`


### Entry 5: INSERT statements for the predict-then-prove test

- **Date:** 2026-12-11
- **Tool:** Claude Code (Claude Opus 5.5)
- **Task (why I used AI here):** Writing long INSERT statements that match my tables column by column is slow and easy to get wrong by hand. I asked the AI to write one good row per parent table, plus three rows that should break a rule, without telling me the outcome, so the predicting stayed my job.
- **Prompt (verbatim):**

  ```text
  Using schema/001_initial.sql, write SQLite INSERT statements for me: first one good row
  in each parent table, then (A) a row that repeats a UNIQUE value, (B) a row that breaks a
  CHECK rule, (C) a child row whose foreign key points at id 999, which does not exist.
  Do NOT run them and do NOT tell me whether they will succeed.
  ```

- **What it produced:** INSERT statements in the chat only (no file): one good row each for time_zone, country, platform_owner, organisation, user, student, class, session and attendance; (A) a second user with the same email, (B) a user with role 'manager', (C) a student whose nationality is country 999.
- **Decision:** Modified
- **Why:** They were written for `001_initial.sql` as I asked, but `practice.db` is built from all five migrations. Countries and time zones are already filled in there, so those two INSERTs had to be dropped. Migration 004 replaced the organisation's `time_zone` with `time_zone_id`, so the organisation row uses 325 (Europe/Dublin) and the student's nationality uses 77 (Ireland). Tests A, B and C stayed as written.
- **What I checked:** Claude confirmed on a throwaway database that the corrected good rows are accepted. [Add: my prediction for A, B and C, what actually happened when I ran them on practice.db with `tools/sql.py`, and what changed when I added `--fk`.]
- **Decisions the AI made that I did not specify:**
  1. Which tables count as parents: every table another table links to (time_zone, country, platform_owner, organisation, user, student, class, session, attendance). `enrolment` and `audit_log` were left out because nothing links to them.
  2. Table and column for each test: (A) `user.email`, (B) `user.role`, (C) `student.nationality` pointing at country 999.
  3. Fixed ids on every row (1, 2, 3) so the links are easy to follow.
  4. `PRAGMA foreign_keys = ON` at the top.
  5. Made-up names, `.test` email addresses, and dates in January 2027 (11 January 2027 is a Monday, so the class weekday is 1).
  6. The organisation row uses the `time_zone` name column from `001_initial.sql`, as asked, even though migration 004 later replaced it with `time_zone_id`.
  7. Not saved to a file; the statements are only in the chat reply.
- **Commit:** None: the statements were run by hand and not saved. What I learned (foreign keys are only checked when each connection switches them on) is recorded in "What I changed after testing" in `docs/data-model.md`, commit `1361c72`.