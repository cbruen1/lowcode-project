-- 005_strict_date_checks.sql
-- Makes every date, time and date-time CHECK rule reject values SQLite cannot read.
--
-- The problem: the rules were written like  CHECK (date(created_at) = created_at).
-- When SQLite cannot read a value as a date at all ('tomorrow', '2026-13-01',
-- '9:00'), date() gives NULL, so the rule works out as NULL rather than false.
-- SQLite only refuses a row when a CHECK is false, so NULL let the bad value in.
-- The fix: compare with IS instead of =.  NULL IS 'tomorrow' is false, so the
-- row is refused, while a real date still passes ('2026-01-05' IS '2026-01-05').
-- tests/test_constraints.py found this.
--
-- SQLite cannot change a CHECK rule on an existing table, so the 8 tables with
-- date fields are rebuilt: copy the rows aside, drop the table, create it again
-- with the corrected rules, and copy the rows back with the same ids. Nothing
-- else about the tables changes. Dropping a table also drops its indexes and
-- triggers, so those are created again at the end, unchanged.
--
-- Never edit this file once it has been applied: add 006_....sql instead.


-- Tables point to each other, so while they are being rebuilt the foreign key
-- checks wait until the end of this file. If anything would be left pointing at
-- nothing, the whole file is refused and nothing changes.
-- This setting switches itself off again when the file finishes.
PRAGMA defer_foreign_keys = ON;


-- 1. Put the current rows aside.
CREATE TABLE organisation_copy AS SELECT * FROM organisation;
CREATE TABLE user_copy         AS SELECT * FROM user;
CREATE TABLE student_copy      AS SELECT * FROM student;
CREATE TABLE class_copy        AS SELECT * FROM class;
CREATE TABLE enrolment_copy    AS SELECT * FROM enrolment;
CREATE TABLE session_copy      AS SELECT * FROM session;
CREATE TABLE attendance_copy   AS SELECT * FROM attendance;
CREATE TABLE audit_log_copy    AS SELECT * FROM audit_log;

-- 2. Remove the old tables (the ones that point at others first).
DROP TABLE audit_log;
DROP TABLE attendance;
DROP TABLE session;
DROP TABLE enrolment;
DROP TABLE class;
DROP TABLE student;
DROP TABLE user;
DROP TABLE organisation;


-- ============================================================== organisation
-- One charity school or NGO using the app.
CREATE TABLE organisation (
    id                    INTEGER PRIMARY KEY,
    name                  TEXT NOT NULL                                    -- required
                          UNIQUE COLLATE NOCASE,                           -- unique, ignoring upper and lower case
    time_zone_id          INTEGER NOT NULL                                 -- required
                          REFERENCES time_zone(id) ON DELETE RESTRICT,     -- must be a real time zone
    privacy_contact_email TEXT NOT NULL                                    -- required
                          CHECK (privacy_contact_email = lower(privacy_contact_email))   -- must already be lowercase
                          CHECK (instr(privacy_contact_email, ' ') = 0     -- email format: no spaces,
                                 AND length(privacy_contact_email) - length(replace(privacy_contact_email, '@', '')) = 1   -- exactly one @,
                                 AND instr(privacy_contact_email, '@') > 1 -- something before the @,
                                 AND substr(privacy_contact_email, instr(privacy_contact_email, '@') + 1) GLOB '?*.?*'),   -- a dot after the @
    active                INTEGER NOT NULL DEFAULT 1                       -- required, starts as 1 (active)
                          CHECK (active IN (0, 1)),                        -- 0 or 1
    class_label           TEXT NOT NULL,                                   -- required, e.g. Class
    teacher_label         TEXT NOT NULL,                                   -- required, e.g. Teacher
    student_label         TEXT NOT NULL,                                   -- required, e.g. Student
    class_label_plural    TEXT NOT NULL,                                   -- required, e.g. Classes
    teacher_label_plural  TEXT NOT NULL,                                   -- required, e.g. Teachers
    student_label_plural  TEXT NOT NULL,                                   -- required, e.g. Students
    created_at            TEXT NOT NULL                                    -- required
                          CHECK (date(created_at) IS created_at)           -- a real date written YYYY-MM-DD
);


-- ============================================================== user
-- One admin or teacher (organiser) who logs in to one organisation.
CREATE TABLE user (
    id                   INTEGER PRIMARY KEY,
    organisation_id      INTEGER NOT NULL                                  -- required
                         REFERENCES organisation(id) ON DELETE RESTRICT,   -- must be a real organisation
    name                 TEXT NOT NULL,                                    -- required
    email                TEXT NOT NULL UNIQUE                              -- required, unique across the whole platform
                         CHECK (email = lower(email))                      -- must already be lowercase
                         CHECK (instr(email, ' ') = 0                      -- email format: no spaces,
                                AND length(email) - length(replace(email, '@', '')) = 1   -- exactly one @,
                                AND instr(email, '@') > 1                  -- something before the @,
                                AND substr(email, instr(email, '@') + 1) GLOB '?*.?*'),   -- a dot after the @
    password_hash        TEXT NOT NULL,                                    -- required (scrambled, never the real password)
    role                 TEXT NOT NULL                                     -- required
                         CHECK (role IN ('admin', 'teacher')),             -- admin or teacher only
    active               INTEGER NOT NULL                                  -- required
                         CHECK (active IN (0, 1)),                         -- 0 or 1
    must_change_password INTEGER NOT NULL                                  -- required
                         CHECK (must_change_password IN (0, 1)),           -- 0 or 1
    mobile               TEXT NOT NULL UNIQUE                              -- required, unique across the whole platform
                         CHECK (mobile GLOB '+[1-9]*'                      -- E.164: a + then a first digit 1 to 9,
                                AND length(mobile) BETWEEN 8 AND 16        -- 7 to 15 digits after the +,
                                AND substr(mobile, 2) NOT GLOB '*[^0-9]*'),   -- digits only after the +
    created_at           TEXT NOT NULL                                     -- required
                         CHECK (date(created_at) IS created_at),           -- a real date written YYYY-MM-DD
    UNIQUE (id, organisation_id)                                           -- lets other tables check "same organisation"
);


-- ============================================================== student
-- One student (attendee) in one organisation. A person in two organisations
-- has a separate record in each.
CREATE TABLE student (
    id              INTEGER PRIMARY KEY,
    organisation_id INTEGER NOT NULL                                       -- required
                    REFERENCES organisation(id) ON DELETE RESTRICT,        -- must be a real organisation
    name            TEXT NOT NULL,                                         -- required
    mobile          TEXT NOT NULL                                          -- required
                    CHECK (mobile GLOB '+[1-9]*'                           -- E.164: a + then a first digit 1 to 9,
                           AND length(mobile) BETWEEN 8 AND 16             -- 7 to 15 digits after the +,
                           AND substr(mobile, 2) NOT GLOB '*[^0-9]*'),     -- digits only after the +
    email           TEXT NOT NULL                                          -- required
                    CHECK (email = lower(email))                           -- must already be lowercase
                    CHECK (instr(email, ' ') = 0                           -- email format: no spaces,
                           AND length(email) - length(replace(email, '@', '')) = 1   -- exactly one @,
                           AND instr(email, '@') > 1                       -- something before the @,
                           AND substr(email, instr(email, '@') + 1) GLOB '?*.?*'),   -- a dot after the @
    nationality     INTEGER NOT NULL                                       -- required
                    REFERENCES country(id) ON DELETE RESTRICT,             -- must be a real country
    active          INTEGER NOT NULL DEFAULT 1                             -- required, starts as 1 (active)
                    CHECK (active IN (0, 1)),                              -- 0 or 1
    created_at      TEXT NOT NULL                                          -- required
                    CHECK (date(created_at) IS created_at),                -- a real date written YYYY-MM-DD
    UNIQUE (organisation_id, mobile),                                      -- a mobile is used once per organisation
    UNIQUE (organisation_id, email),                                       -- an email is used once per organisation
    UNIQUE (id, organisation_id)                                           -- lets other tables check "same organisation"
);


-- ============================================================== class
-- One class (event) run by an organisation, either one-off or weekly.
CREATE TABLE class (
    id                           INTEGER PRIMARY KEY,
    organisation_id              INTEGER NOT NULL                          -- required
                                 REFERENCES organisation(id) ON DELETE RESTRICT,   -- must be a real organisation
    teacher_id                   INTEGER NOT NULL                          -- required
                                 REFERENCES user(id) ON DELETE RESTRICT,   -- must be a real user
    co_teacher_id                INTEGER                                   -- optional
                                 REFERENCES user(id) ON DELETE RESTRICT,   -- if filled in, must be a real user
    name                         TEXT NOT NULL,                            -- required
    description                  TEXT NOT NULL,                            -- required
    class_type                   TEXT NOT NULL                             -- required
                                 CHECK (class_type IN ('one-off', 'weekly')),   -- one-off or weekly only
    weekday                      INTEGER                                   -- required for weekly (see the rules below)
                                 CHECK (weekday BETWEEN 1 AND 7),          -- 1 (Monday) to 7 (Sunday) if present
    start_time                   TEXT NOT NULL                             -- required
                                 CHECK (strftime('%H:%M', start_time) IS start_time),   -- a real time written HH:MM
    duration_minutes             INTEGER NOT NULL DEFAULT 120              -- required, default 120
                                 CHECK (duration_minutes > 0),             -- more than 0
    first_date                   TEXT NOT NULL                             -- required
                                 CHECK (date(first_date) IS first_date),   -- a real date written YYYY-MM-DD
    end_date                     TEXT                                      -- optional
                                 CHECK (end_date IS NULL OR date(end_date) IS end_date),   -- if present, a real YYYY-MM-DD date
    late_after_minutes           INTEGER NOT NULL DEFAULT 15               -- required, default 15
                                 CHECK (late_after_minutes >= 0),          -- 0 or more
    qr_checkin_enabled           INTEGER NOT NULL DEFAULT 0                -- required, default 0 (off)
                                 CHECK (qr_checkin_enabled IN (0, 1)),     -- 0 or 1
    checkin_opens_before_minutes INTEGER NOT NULL DEFAULT 15               -- required, default 15
                                 CHECK (checkin_opens_before_minutes >= 0),    -- 0 or more
    checkin_closes_after_minutes INTEGER NOT NULL DEFAULT 30               -- required, default 30
                                 CHECK (checkin_closes_after_minutes >= 0),    -- 0 or more
    active                       INTEGER NOT NULL DEFAULT 1                -- required, starts as 1 (active)
                                 CHECK (active IN (0, 1)),                 -- 0 or 1
    created_at                   TEXT NOT NULL                             -- required
                                 CHECK (date(created_at) IS created_at),   -- a real date written YYYY-MM-DD
    UNIQUE (id, organisation_id),                                          -- lets other tables check "same organisation"
    FOREIGN KEY (teacher_id, organisation_id)
        REFERENCES user(id, organisation_id) ON DELETE RESTRICT,           -- the teacher is in this class's organisation
    FOREIGN KEY (co_teacher_id, organisation_id)
        REFERENCES user(id, organisation_id) ON DELETE RESTRICT,           -- the co-teacher is too (checked only if filled in)
    CHECK (co_teacher_id IS NULL OR co_teacher_id <> teacher_id),          -- the co-teacher is not the teacher
    CHECK ((class_type = 'weekly' AND weekday IS NOT NULL)
        OR (class_type = 'one-off' AND weekday IS NULL)),                  -- weekday filled in for weekly, empty for one-off
    CHECK (class_type <> 'weekly'
        OR weekday = ((CAST(strftime('%w', first_date) AS INTEGER) + 6) % 7) + 1),   -- weekday matches first_date (Sunday 0 becomes 7)
    CHECK (end_date IS NULL OR end_date >= first_date),                    -- end date is not before the first date
    CHECK (class_type <> 'one-off' OR end_date IS NULL OR end_date = first_date)   -- one-off: end date empty or the first date
);


-- ============================================================== enrolment
-- One student being in one class, from a start date until an optional end date.
CREATE TABLE enrolment (
    id              INTEGER PRIMARY KEY,
    organisation_id INTEGER NOT NULL                                       -- required
                    REFERENCES organisation(id) ON DELETE RESTRICT,        -- must be a real organisation
    class_id        INTEGER NOT NULL                                       -- required
                    REFERENCES class(id) ON DELETE RESTRICT,               -- must be a real class
    student_id      INTEGER NOT NULL                                       -- required
                    REFERENCES student(id) ON DELETE RESTRICT,             -- must be a real student
    start_date      TEXT NOT NULL                                          -- required
                    CHECK (date(start_date) IS start_date),                -- a real date written YYYY-MM-DD
    end_date        TEXT                                                   -- optional: empty means still enrolled
                    CHECK (end_date IS NULL OR date(end_date) IS end_date),   -- if present, a real YYYY-MM-DD date
    CHECK (end_date IS NULL OR end_date >= start_date),                    -- end date is not before the start date
    FOREIGN KEY (class_id, organisation_id)
        REFERENCES class(id, organisation_id) ON DELETE RESTRICT,          -- the class is in this organisation
    FOREIGN KEY (student_id, organisation_id)
        REFERENCES student(id, organisation_id) ON DELETE RESTRICT         -- the student is in this organisation
);


-- ============================================================== session
-- One date on which a class runs (a one-off class has exactly one).
CREATE TABLE session (
    id              INTEGER PRIMARY KEY,
    organisation_id INTEGER NOT NULL                                       -- required
                    REFERENCES organisation(id) ON DELETE RESTRICT,        -- must be a real organisation
    class_id        INTEGER NOT NULL                                       -- required
                    REFERENCES class(id) ON DELETE RESTRICT,               -- must be a real class
    date            TEXT NOT NULL                                          -- required, local date
                    CHECK (date(date) IS date),                            -- a real date written YYYY-MM-DD
    starts_at       TEXT NOT NULL                                          -- required, in UTC
                    CHECK (strftime('%Y-%m-%d %H:%M', starts_at) IS starts_at),   -- a real date-time written YYYY-MM-DD HH:MM
    status          TEXT NOT NULL                                          -- required
                    CHECK (status IN ('scheduled', 'cancelled')),          -- scheduled or cancelled only
    qr_token        TEXT UNIQUE,                                           -- optional, never repeated
    UNIQUE (class_id, date),                                               -- one session per class per date
    UNIQUE (id, organisation_id),                                          -- lets other tables check "same organisation"
    FOREIGN KEY (class_id, organisation_id)
        REFERENCES class(id, organisation_id) ON DELETE RESTRICT           -- the class is in this organisation
);


-- ============================================================== attendance
-- One student's attendance at one session (or a QR check-in from someone not yet on file).
CREATE TABLE attendance (
    id                  INTEGER PRIMARY KEY,
    organisation_id     INTEGER NOT NULL                                   -- required
                        REFERENCES organisation(id) ON DELETE RESTRICT,    -- must be a real organisation
    session_id          INTEGER NOT NULL                                   -- required
                        REFERENCES session(id) ON DELETE RESTRICT,         -- must be a real session
    student_id          INTEGER                                            -- optional: empty for someone not yet on file
                        REFERENCES student(id) ON DELETE RESTRICT,         -- if filled in, must be a real student
    submitted_name      TEXT,                                              -- optional: the name typed at QR check-in
    submitted_mobile    TEXT                                               -- optional (required for self check-in, see below)
                        CHECK (submitted_mobile IS NULL
                               OR (submitted_mobile GLOB '+[1-9]*'         -- E.164: a + then a first digit 1 to 9,
                                   AND length(submitted_mobile) BETWEEN 8 AND 16   -- 7 to 15 digits after the +,
                                   AND substr(submitted_mobile, 2) NOT GLOB '*[^0-9]*')),   -- digits only after the +
    status              TEXT NOT NULL                                      -- required
                        CHECK (status IN ('present', 'late', 'absent', 'excused', 'rejected')),   -- allowed values only
    source              TEXT NOT NULL                                      -- required
                        CHECK (source IN ('teacher', 'self')),             -- teacher or self only
    enrolled            INTEGER NOT NULL                                   -- required
                        CHECK (enrolled IN (0, 1)),                        -- 0 or 1
    recorded_by_user_id INTEGER                                            -- optional: empty for a QR self check-in
                        REFERENCES user(id) ON DELETE RESTRICT,            -- if filled in, must be a real user
    recorded_at         TEXT NOT NULL                                      -- required, in UTC
                        CHECK (strftime('%Y-%m-%d %H:%M', recorded_at) IS recorded_at),   -- a real date-time written YYYY-MM-DD HH:MM
    UNIQUE (session_id, student_id),                                       -- one record per student per session
    UNIQUE (session_id, submitted_mobile),                                 -- one QR check-in per mobile per session
    UNIQUE (id, organisation_id),                                          -- lets the audit log check "same organisation"
    CHECK (source <> 'self' OR submitted_mobile IS NOT NULL),              -- a self check-in must have a mobile
    CHECK (status <> 'rejected' OR source = 'self'),                       -- only a self check-in can be rejected
    CHECK (source <> 'teacher' OR recorded_by_user_id IS NOT NULL),        -- a teacher record must say which teacher
    FOREIGN KEY (session_id, organisation_id)
        REFERENCES session(id, organisation_id) ON DELETE RESTRICT,        -- the session is in this organisation
    FOREIGN KEY (student_id, organisation_id)
        REFERENCES student(id, organisation_id) ON DELETE RESTRICT,        -- the student is too (checked only if filled in)
    FOREIGN KEY (recorded_by_user_id, organisation_id)
        REFERENCES user(id, organisation_id) ON DELETE RESTRICT            -- the recording teacher is too (checked only if filled in)
);


-- ============================================================== audit_log
-- A history of who did what, and when. Holds no personal data: only ids,
-- action names and status changes. Never deleted or changed (enforced by the app).
CREATE TABLE audit_log (
    id                INTEGER PRIMARY KEY,
    organisation_id   INTEGER NOT NULL                                     -- required
                      REFERENCES organisation(id) ON DELETE RESTRICT,      -- must be a real organisation
    user_id           INTEGER                                              -- optional: the admin or teacher who did it
                      REFERENCES user(id) ON DELETE RESTRICT,              -- if filled in, must be a real user
    platform_owner_id INTEGER                                              -- optional: filled in when the platform owner did it
                      REFERENCES platform_owner(id) ON DELETE RESTRICT,    -- if filled in, must be the real platform owner
    action            TEXT NOT NULL                                        -- required
                      CHECK (length(action) BETWEEN 1 AND 60),             -- 1 to 60 characters
    class_id          INTEGER                                              -- optional: the class it was about
                      REFERENCES class(id) ON DELETE RESTRICT,             -- if filled in, must be a real class
    session_id        INTEGER                                              -- optional: the session it was about
                      REFERENCES session(id) ON DELETE RESTRICT,           -- if filled in, must be a real session
    attendance_id     INTEGER                                              -- optional: the attendance record it was about
                      REFERENCES attendance(id) ON DELETE RESTRICT,        -- if filled in, must be a real attendance record
    student_id        INTEGER                                              -- optional: the student it was about
                      REFERENCES student(id) ON DELETE RESTRICT,           -- if filled in, must be a real student
    before            TEXT,                                                -- optional: the value before the change
    after             TEXT,                                                -- optional: the value after the change
    timestamp         TEXT NOT NULL                                        -- required, in UTC
                      CHECK (datetime(timestamp) IS timestamp),            -- a real date-time written YYYY-MM-DD HH:MM:SS
    CHECK (user_id IS NULL OR platform_owner_id IS NULL),                  -- not done by a user AND the platform owner
    FOREIGN KEY (user_id, organisation_id)
        REFERENCES user(id, organisation_id) ON DELETE RESTRICT,           -- the user is in this organisation (if filled in)
    FOREIGN KEY (class_id, organisation_id)
        REFERENCES class(id, organisation_id) ON DELETE RESTRICT,          -- the class is in this organisation (if filled in)
    FOREIGN KEY (session_id, organisation_id)
        REFERENCES session(id, organisation_id) ON DELETE RESTRICT,        -- the session is in this organisation (if filled in)
    FOREIGN KEY (attendance_id, organisation_id)
        REFERENCES attendance(id, organisation_id) ON DELETE RESTRICT,     -- the attendance record is too (if filled in)
    FOREIGN KEY (student_id, organisation_id)
        REFERENCES student(id, organisation_id) ON DELETE RESTRICT         -- the student is in this organisation (if filled in)
);


-- 3. Copy the rows back, with the same ids (the ones others point to first).
INSERT INTO organisation (id, name, time_zone_id, privacy_contact_email, active,
                          class_label, teacher_label, student_label,
                          class_label_plural, teacher_label_plural, student_label_plural, created_at)
    SELECT id, name, time_zone_id, privacy_contact_email, active,
           class_label, teacher_label, student_label,
           class_label_plural, teacher_label_plural, student_label_plural, created_at
    FROM organisation_copy;

INSERT INTO user (id, organisation_id, name, email, password_hash, role, active,
                  must_change_password, mobile, created_at)
    SELECT id, organisation_id, name, email, password_hash, role, active,
           must_change_password, mobile, created_at
    FROM user_copy;

INSERT INTO student (id, organisation_id, name, mobile, email, nationality, active, created_at)
    SELECT id, organisation_id, name, mobile, email, nationality, active, created_at
    FROM student_copy;

INSERT INTO class (id, organisation_id, teacher_id, co_teacher_id, name, description, class_type,
                   weekday, start_time, duration_minutes, first_date, end_date, late_after_minutes,
                   qr_checkin_enabled, checkin_opens_before_minutes, checkin_closes_after_minutes,
                   active, created_at)
    SELECT id, organisation_id, teacher_id, co_teacher_id, name, description, class_type,
           weekday, start_time, duration_minutes, first_date, end_date, late_after_minutes,
           qr_checkin_enabled, checkin_opens_before_minutes, checkin_closes_after_minutes,
           active, created_at
    FROM class_copy;

INSERT INTO enrolment (id, organisation_id, class_id, student_id, start_date, end_date)
    SELECT id, organisation_id, class_id, student_id, start_date, end_date
    FROM enrolment_copy;

INSERT INTO session (id, organisation_id, class_id, date, starts_at, status, qr_token)
    SELECT id, organisation_id, class_id, date, starts_at, status, qr_token
    FROM session_copy;

INSERT INTO attendance (id, organisation_id, session_id, student_id, submitted_name, submitted_mobile,
                        status, source, enrolled, recorded_by_user_id, recorded_at)
    SELECT id, organisation_id, session_id, student_id, submitted_name, submitted_mobile,
           status, source, enrolled, recorded_by_user_id, recorded_at
    FROM attendance_copy;

INSERT INTO audit_log (id, organisation_id, user_id, platform_owner_id, action, class_id,
                       session_id, attendance_id, student_id, before, after, timestamp)
    SELECT id, organisation_id, user_id, platform_owner_id, action, class_id,
           session_id, attendance_id, student_id, before, after, timestamp
    FROM audit_log_copy;


-- 4. Remove the copies.
DROP TABLE organisation_copy;
DROP TABLE user_copy;
DROP TABLE student_copy;
DROP TABLE class_copy;
DROP TABLE enrolment_copy;
DROP TABLE session_copy;
DROP TABLE attendance_copy;
DROP TABLE audit_log_copy;


-- 5. Put back the indexes and triggers that were dropped with their tables (unchanged from 001).

-- Only one ACTIVE admin per organisation (inactive old admins are kept).
CREATE UNIQUE INDEX one_active_admin_per_organisation
    ON user (organisation_id)
    WHERE role = 'admin' AND active = 1;                                   -- unique, but only for active admins

-- A student can be in a class only once at a time, but can rejoin later.
CREATE UNIQUE INDEX one_open_enrolment_per_student_per_class
    ON enrolment (class_id, student_id)
    WHERE end_date IS NULL;                                                -- unique, but only for open enrolments

-- Triggers: automatic checks that run whenever a session is added or changed.
-- They reject a session whose date does not fit its class.
CREATE TRIGGER session_date_fits_class_on_insert
BEFORE INSERT ON session
BEGIN
    SELECT RAISE(ABORT, 'Session date is before the first date of its class')
    FROM class WHERE id = NEW.class_id AND NEW.date < first_date;
    SELECT RAISE(ABORT, 'Session date is after the end date of its class')
    FROM class WHERE id = NEW.class_id AND end_date IS NOT NULL AND NEW.date > end_date;
    SELECT RAISE(ABORT, 'Session date is not on the weekday of its weekly class')
    FROM class WHERE id = NEW.class_id AND class_type = 'weekly'
        AND ((CAST(strftime('%w', NEW.date) AS INTEGER) + 6) % 7) + 1 <> weekday;
    SELECT RAISE(ABORT, 'A one-off class can only have a session on its first date')
    FROM class WHERE id = NEW.class_id AND class_type = 'one-off' AND NEW.date <> first_date;
END;

CREATE TRIGGER session_date_fits_class_on_update
BEFORE UPDATE ON session
BEGIN
    SELECT RAISE(ABORT, 'Session date is before the first date of its class')
    FROM class WHERE id = NEW.class_id AND NEW.date < first_date;
    SELECT RAISE(ABORT, 'Session date is after the end date of its class')
    FROM class WHERE id = NEW.class_id AND end_date IS NOT NULL AND NEW.date > end_date;
    SELECT RAISE(ABORT, 'Session date is not on the weekday of its weekly class')
    FROM class WHERE id = NEW.class_id AND class_type = 'weekly'
        AND ((CAST(strftime('%w', NEW.date) AS INTEGER) + 6) % 7) + 1 <> weekday;
    SELECT RAISE(ABORT, 'A one-off class can only have a session on its first date')
    FROM class WHERE id = NEW.class_id AND class_type = 'one-off' AND NEW.date <> first_date;
END;
