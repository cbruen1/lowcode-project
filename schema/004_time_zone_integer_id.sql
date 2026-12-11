-- 004_time_zone_integer_id.sql
-- Gives the time_zone table an INTEGER id, like every other table, and makes
-- organisation point to that id (new column time_zone_id) instead of the name.
--
-- SQLite cannot add a primary key or change a foreign key on an existing
-- table, so both tables are rebuilt: copy the rows aside, drop the table,
-- create it again with the new design, and copy the rows back. Every
-- organisation keeps its id, so the users, students, classes and other
-- records that point to it are not touched.
--
-- Never edit this file once it has been applied: add 005_....sql instead.


-- Other tables point to organisation, so while it is being rebuilt the
-- foreign key checks wait until the end of this file. If anything would be
-- left pointing at nothing, the whole file is refused and nothing changes.
-- This setting switches itself off again when the file finishes.
PRAGMA defer_foreign_keys = ON;


-- 1. Put the current rows aside.
CREATE TABLE time_zone_copy AS
    SELECT rowid AS old_order, name FROM time_zone;
CREATE TABLE organisation_copy AS
    SELECT * FROM organisation;

DROP TABLE organisation;
DROP TABLE time_zone;


-- ============================================================== time_zone
-- The official time zone names an organisation's time zone is chosen from.
-- Shared by the whole platform.
CREATE TABLE time_zone (
    id   INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE                              -- required, each time zone name appears once
);

-- Same names, same order as before (alphabetical), so ids run 1, 2, 3 ...
INSERT INTO time_zone (name)
    SELECT name FROM time_zone_copy ORDER BY old_order;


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
                          CHECK (date(created_at) = created_at)            -- a real date written YYYY-MM-DD
);

-- Same organisations with the same ids; each time zone name becomes its id.
INSERT INTO organisation (
    id, name, time_zone_id, privacy_contact_email, active,
    class_label, teacher_label, student_label,
    class_label_plural, teacher_label_plural, student_label_plural, created_at
)
SELECT o.id, o.name, t.id, o.privacy_contact_email, o.active,
       o.class_label, o.teacher_label, o.student_label,
       o.class_label_plural, o.teacher_label_plural, o.student_label_plural, o.created_at
FROM organisation_copy AS o
JOIN time_zone AS t ON t.name = o.time_zone;


-- 2. Remove the copies.
DROP TABLE organisation_copy;
DROP TABLE time_zone_copy;
