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

### Entry 1: Generate the initial schema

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
- **Commit:** `Add initial schema from data model (delete rule: RESTRICT)`

### Entry 2: Add unique id field to time_zone table that was previously omitted.

- **Date:** 2026-11-29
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

### Entry 3: Rewrite the app code to work with the new database schema

- **Date:** 2026-12-05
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
- **Decision:** Accepted / Modified / Rejected
- **Why:** [what made you accept, change or throw it away]
- **What I checked:** [how you verified it: read it field by field, ran tools/check_db.py, ran the tests, restarted the app ...]
- **Decisions the AI made that I did not specify:** [paste the answer to prompt 05, or "none"]
- **Commit:** [the commit message or hash where this landed]