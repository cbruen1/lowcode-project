# Data model for Presently app.

## The app in one sentence

Charities and NGOs will use the Presently app to record attendance data for their classes and events.

## Entities (the things the app stores)

- One platform owner, not part of any organisation. 
- A user (teacher or admin) belongs to exactly one organisation. 
- A student can be part of multiple organisations. If a student is in multiple organisations, they have **separate records in each one**, so nothing is shared between organisations.
- The country list is shared by the whole platform. 
- The time zone list is shared by the whole platform.

| Entity | One row means... |
|---|---|
| platform_owner | one person who runs the whole platform and creates organisations |
| organisation | one charity school or NGO using the app, with its own words for class / teacher / student |
| user | one admin or teacher (organiser) who logs in to one organisation |
| student | one student (attendee) in one organisation |
| country | one country, used for a student's nationality (shared by all organisations) |
| time_zone | one official time zone name, used for an organisation's time zone (shared by all organisations) |
| class | one class (event) run by an organisation, either one-off or weekly |
| enrolment | one student being in one class, from a start date until an optional end date |
| session | one date on which a class runs (a one-off class has exactly one) |
| attendance | one student's attendance at one session |
| audit_log | an action or event that happened in the app |

## Fields

Dates are stored as TEXT in the form `YYYY-MM-DD`, times as TEXT `HH:MM`, and yes/no settings as INTEGER `1` (yes) or `0` (no).

Rules that apply to many fields:

- **Date, time and date-time fields** each have a CHECK rule: the value must be a real date or time written exactly in its form. So `2027-02-30`, `2027-1-5`, `9:5` and `tomorrow` are rejected. The rule is written with `IS`, for example `CHECK (date(created_at) IS created_at)`, not `=`: when SQLite cannot read a value as a date at all, `date()` gives NULL, and SQLite lets a row in when a CHECK works out as NULL rather than false. Because every date is written `YYYY-MM-DD`, comparing two dates as text gives the right answer (used for the "end not before start" rules).
- **Mobile numbers** have a CHECK rule for the E.164 format: they start with `+`, followed by 7 to 15 digits only, and the first digit is not `0`. So `+353871234567` is accepted, while `0871234567` and `+353 87 123 4567` are rejected.
- **Emails** (every email field) are stored in lowercase and have two CHECK rules:
  - **lowercase:** the value must already be all lowercase, so `Aoife@Example.com` is rejected and the app must lowercase it before saving.
  - **email format:** no spaces, exactly one `@`, at least one character before the `@`, and after the `@` a dot with at least one character on each side. So `aoife@example.com` is accepted, while `aoife.example.com`, `aoife@example` and `aoife @example.com` are rejected. This is a basic check only: it cannot prove the address really exists.

### platform_owner 

| Field | Type | Required? | Rules (constraints) | Example |
|---|---|---|---|---|
| id | INTEGER | yes | PRIMARY KEY. CHECK (id = 1), so there can only ever be one platform owner | 1 |
| name | TEXT | yes | NOT NULL | Pat Byrne |
| email | TEXT | yes | NOT NULL, UNIQUE, stored in lowercase, CHECK (lowercase and email format) | owner@presently.example |
| password_hash | TEXT | yes | NOT NULL (stored scrambled, never the real password) | $argon2id$... |
| must_change_password | INTEGER | yes | NOT NULL, CHECK (0 or 1) | 0 |

### organisation

| Field | Type | Required? | Rules (constraints) | Example |
|---|---|---|---|---|
| id | INTEGER | yes | PRIMARY KEY | 1 |
| name | TEXT | yes | NOT NULL. Unique: two organisations cannot share a name, ignoring upper and lower case, so "St Brigid's" and "st brigid's" count as the same name: UNIQUE COLLATE NOCASE | St Brigid's Community School |
| time_zone_id | INTEGER | yes | NOT NULL, FOREIGN KEY to time_zone(id). Holds the id of the organisation's time zone, which must be one of the official time zone names in the time_zone table | 325 (the id of Europe/Dublin in time_zone) |
| privacy_contact_email | TEXT | yes | NOT NULL, stored in lowercase, CHECK (lowercase and email format) | privacy@stbrigids.example |
| active | INTEGER | yes | NOT NULL, CHECK (0 or 1), starts as 1 (active) when the organisation is added | 1 |
| class_label | TEXT | yes | NOT NULL. Chosen from a ready-made set, then editable | Class |
| teacher_label | TEXT | yes | NOT NULL. Chosen from a ready-made set, then editable | Teacher |
| student_label | TEXT | yes | NOT NULL. Chosen from a ready-made set, then editable | Student |
| class_label_plural | TEXT | yes | NOT NULL. plurals of class / event | Classes |
| teacher_label_plural | TEXT | yes | NOT NULL. Plurals of Teacher / Organiser | Teachers |
| student_label_plural | TEXT | yes | NOT NULL. Plurals of Student / Attendee | Students |
| created_at | TEXT | yes | NOT NULL, `YYYY-MM-DD`, CHECK (real date) | 2027-01-13 |

Ready-made label sets: "Class / Teacher / Student" and "Event / Organiser / Attendee" for singular, "Classes / Teachers / Students" and "Events / Organisers / Attendees" for plural to be used where plural labels are correct.

### user (admins and teachers)

| Field | Type | Required? | Rules (constraints) | Example |
|---|---|---|---|---|
| id | INTEGER | yes | PRIMARY KEY | 1 |
| organisation_id | INTEGER | yes | NOT NULL, FOREIGN KEY to organisation(id) | 1 |
| name | TEXT | yes | NOT NULL | Siobhán Kelly |
| email | TEXT | yes | NOT NULL, UNIQUE across the entire platform, stored in lowercase, CHECK (lowercase and email format) | siobhan@stbrigids.example |
| password_hash | TEXT | yes | NOT NULL (stored scrambled) | $argon2id$... |
| role | TEXT | yes | NOT NULL, CHECK (admin or teacher). Only ONE active admin per organisation: UNIQUE (organisation_id) for rows where role = admin and active = 1 | teacher |
| active | INTEGER | yes | NOT NULL, CHECK (0 or 1) | 1 |
| must_change_password | INTEGER | yes | NOT NULL, CHECK (0 or 1) | 1 |
| mobile | TEXT | yes | NOT NULL, unique across the platform. International E.164 format, includes country code, excludes formatting characters (spaces, hyphens, or parentheses). CHECK (mobile format) | +353871234567 |
| created_at | TEXT | yes | NOT NULL, `YYYY-MM-DD`, CHECK (real date) | 2027-01-13 |

Extra rule: the pair (id, organisation_id) is UNIQUE. This lets the class table check that its teacher and co-teacher belong to the same organisation as the class, and the attendance table and audit log check the same for the teacher who recorded or did something.

### student

| Field | Type | Required? | Rules (constraints) | Example |
|---|---|---|---|---|
| id | INTEGER | yes | PRIMARY KEY | 1 |
| organisation_id | INTEGER | yes | NOT NULL, FOREIGN KEY to organisation(id) | 1 |
| name | TEXT | yes | NOT NULL | Aoife Murphy |
| mobile | TEXT | yes | NOT NULL, unique per organisation, can exist in different organisations. International E.164 format, includes country code, excludes formatting characters (spaces, hyphens, or parentheses). CHECK (mobile format) | +353871234567 |
| email | TEXT | yes | NOT NULL, UNIQUE per organisation, can exist in different organisations, stored in lowercase, CHECK (lowercase and email format) | aoife@example.com |
| nationality | INTEGER | yes | NOT NULL, FOREIGN KEY to country(id). Holds the id of the student's country | 5 (the id of Somalia in country) |
| active | INTEGER | yes | NOT NULL, CHECK (0 or 1), default is 1 | 1 |
| created_at | TEXT | yes | NOT NULL, `YYYY-MM-DD`, CHECK (real date) | 2027-01-13 |

Extra rule: the pair (id, organisation_id) is UNIQUE. This lets the enrolment and attendance tables and the audit log check that the student belongs to the same organisation as the class, session or log entry.

### country

The list of countries a student's nationality is chosen from. It is shared by all organisations, so it has no organisation_id. It is filled with all countries when the database is created, and a country is never deleted.

| Field | Type | Required? | Rules (constraints) | Example |
|---|---|---|---|---|
| id | INTEGER | yes | PRIMARY KEY | 5 |
| name | TEXT | yes | NOT NULL, UNIQUE | Somalia |
| code | TEXT | yes | NOT NULL, UNIQUE. The ISO 3166-1 two-letter country code. CHECK (exactly two capital letters A to Z) | SO |

### time_zone

SQLite has no built-in list of time zones, so a trigger cannot tell a real time zone from a typo such as "Europe/Dublinn". Instead, this table holds the official list of time zone names (the IANA list, which Python and most software use), and an organisation's time_zone_id must point to one of them. Like country, it is shared by the whole platform and filled in when the database is created. Like every other table, it has an INTEGER id, and the organisation table links to that id.

| Field | Type | Required? | Rules (constraints) | Example |
|---|---|---|---|---|
| id | INTEGER | yes | PRIMARY KEY | 325 |
| name | TEXT | yes | NOT NULL, UNIQUE. An official time zone name | Europe/Dublin |

No CHECK rule, on purpose (`tools/check_db.py` asks about this): official names have no fixed pattern a CHECK could test (`UTC`, `Europe/Dublin`, `America/Argentina/Buenos_Aires`). The list itself is the rule: it is filled in from the official list when the database is built, and the app offers no way to add to it.

### class

| Field | Type | Required? | Rules (constraints) | Example |
|---|---|---|---|---|
| id | INTEGER | yes | PRIMARY KEY | 1 |
| organisation_id | INTEGER | yes | NOT NULL, FOREIGN KEY to organisation(id) | 1 |
| teacher_id | INTEGER | yes | NOT NULL, FOREIGN KEY to user(id). Same organisation: FOREIGN KEY (teacher_id, organisation_id) to user(id, organisation_id) | 2 |
| co_teacher_id | INTEGER | no | FOREIGN KEY to user(id). Optional co-teacher / co-organiser. Same organisation: FOREIGN KEY (co_teacher_id, organisation_id) to user(id, organisation_id). CHECK (empty, or not the same person as teacher_id) | 3 |
| name | TEXT | yes | NOT NULL | Beginners' English |
| description | TEXT | yes | NOT NULL | Conversation practice class for new arrivals |
| class_type | TEXT | yes | NOT NULL, CHECK (one-off or weekly) | weekly |
| weekday | INTEGER | for weekly classes | Required for weekly classes, empty for one-off classes. CHECK (1 to 7, Monday = 1) if present. CHECK (must be filled in when class_type is weekly, and empty when class_type is one-off). CHECK (for a weekly class, must be the day of the week that first_date falls on). Note for the schema: SQLite's `strftime('%w', first_date)` counts Sunday as 0, so it must be turned into Monday = 1 ... Sunday = 7 before comparing | 1 (2027-01-11 is a Monday) |
| start_time | TEXT | yes | NOT NULL, local time `HH:MM`, CHECK (real time) | 10:00 |
| duration_minutes | INTEGER | yes | NOT NULL, default 120, CHECK (more than 0) | 120 |
| first_date | TEXT | yes | NOT NULL, `YYYY-MM-DD`, CHECK (real date). For a one-off class this is its only date | 2027-01-11 |
| end_date | TEXT | no | Optional, must be in `YYYY-MM-DD` format if present, CHECK (real date). CHECK (empty, or on or after first_date). CHECK (for a one-off class: empty, or the same as first_date) | 2027-06-28 |
| late_after_minutes | INTEGER | yes | NOT NULL, default 15, CHECK (0 or more) | 15 |
| qr_checkin_enabled | INTEGER | yes | NOT NULL, CHECK (0 or 1), default 0 | 1 |
| checkin_opens_before_minutes | INTEGER | yes | NOT NULL, default 15, CHECK (0 or more) | 15 |
| checkin_closes_after_minutes | INTEGER | yes | NOT NULL, default 30, CHECK (0 or more) | 30 |
| active | INTEGER | yes | NOT NULL, CHECK (0 or 1), default 1 | 1 |
| created_at | TEXT | yes | NOT NULL, `YYYY-MM-DD`, CHECK (real date) | 2027-01-13 |

Extra rule: the pair (id, organisation_id) is UNIQUE. This lets the enrolment and session tables and the audit log check that they belong to the same organisation as the class.

### enrolment

| Field | Type | Required? | Rules (constraints) | Example |
|---|---|---|---|---|
| id | INTEGER | yes | PRIMARY KEY | 1 |
| organisation_id | INTEGER | yes | NOT NULL, FOREIGN KEY to organisation(id). The organisation of both the class and the student | 1 |
| class_id | INTEGER | yes | NOT NULL, FOREIGN KEY to class(id). Same organisation: FOREIGN KEY (class_id, organisation_id) to class(id, organisation_id) | 1 |
| student_id | INTEGER | yes | NOT NULL, FOREIGN KEY to student(id). Same organisation: FOREIGN KEY (student_id, organisation_id) to student(id, organisation_id) | 1 |
| start_date | TEXT | yes | NOT NULL, `YYYY-MM-DD`, CHECK (real date) | 2027-01-13 |
| end_date | TEXT | no | `YYYY-MM-DD`, CHECK (real date). Empty means still enrolled; filled in when the student leaves the class. CHECK (empty, or on or after start_date) | 2027-03-13 |

A student can be in a class only once at a time. A student can leave a class and rejoin later.

Database rule for this: UNIQUE (class_id, student_id) for rows where end_date is empty. Only one open enrolment per student per class is allowed, but any number of ended ones are, so rejoining works.

A student can only be enrolled in a class of their own organisation. The two "same organisation" links above make the database reject an enrolment where the class and the student belong to different organisations.

### session

| Field | Type | Required? | Rules (constraints) | Example |
|---|---|---|---|---|
| id | INTEGER | yes | PRIMARY KEY | 1 |
| organisation_id | INTEGER | yes | NOT NULL, FOREIGN KEY to organisation(id). The organisation of the session's class | 1 |
| class_id | INTEGER | yes | NOT NULL, FOREIGN KEY to class(id). Same organisation: FOREIGN KEY (class_id, organisation_id) to class(id, organisation_id) | 1 |
| date | TEXT | yes | NOT NULL, local date `YYYY-MM-DD`, CHECK (real date). A class has one session per date: UNIQUE (class_id, date) | 2027-01-11 |
| starts_at | TEXT | yes | NOT NULL, the start in UTC, so daylight-saving changes can't shift it. `YYYY-MM-DD HH:MM`, CHECK (real date and time) | 2027-01-11 19:00 |
| status | TEXT | yes | NOT NULL, CHECK (scheduled or cancelled). Cancelled sessions are kept | scheduled |
| qr_token | TEXT | no | UNIQUE, the secret part of the session's QR check-in link, only if QR code check-in is selected for the class | k3J9xQ... |

Extra rule: the pair (id, organisation_id) is UNIQUE. This lets the attendance table and the audit log check that they belong to the same organisation as the session.

**Database trigger for session dates.** A trigger is an automatic check that SQLite runs whenever a session is added or changed. If the session breaks a rule, the trigger rejects it with a message. It checks that the session's date:

- is on or after the class's first_date
- is not after the class's end_date, if the class has one
- for a weekly class, falls on the class's weekday (using the same Monday = 1 ... Sunday = 7 conversion as the class weekday rule)
- for a one-off class, is the class's first_date. Together with UNIQUE (class_id, date), this means a one-off class can only ever have one session.

The trigger checks a session when it is added or changed. If a class's dates or weekday are changed later, its existing sessions are not re-checked.

### attendance

| Field | Type | Required? | Rules (constraints) | Example |
|---|---|---|---|---|
| id | INTEGER | yes | PRIMARY KEY | 1 |
| organisation_id | INTEGER | yes | NOT NULL, FOREIGN KEY to organisation(id). The organisation of the session, the student and the recording teacher | 1 |
| session_id | INTEGER | yes | NOT NULL, FOREIGN KEY to session(id). Same organisation: FOREIGN KEY (session_id, organisation_id) to session(id, organisation_id) | 1 |
| student_id | INTEGER | no | FOREIGN KEY to student(id). Empty only for a QR check-in from someone not yet on file. One record per student per session: UNIQUE (session_id, student_id). Same organisation: FOREIGN KEY (student_id, organisation_id) to student(id, organisation_id), checked only when student_id is filled in | 1 |
| submitted_name | TEXT | no | The name typed at QR check-in | Aoife Murphy |
| submitted_mobile | TEXT | no | required when source is self, the mobile typed at QR check-in, international E.164 format. CHECK (mobile format, if present). CHECK (must be filled in when source is self). One QR check-in per mobile per session: UNIQUE (session_id, submitted_mobile), checked only when filled in | +353865550101 |
| status | TEXT | yes | NOT NULL, CHECK (present, late, absent, excused or rejected). "rejected" means a teacher declined a QR self check-in, for example from a stranger or a mistyped number. CHECK (rejected only when source is self) | present |
| source | TEXT | yes | NOT NULL, CHECK (teacher or self) | teacher |
| enrolled | INTEGER | yes | NOT NULL, CHECK (0 or 1). Was the person already enrolled in the class when they checked in? | 1 |
| recorded_by_user_id | INTEGER | no | FOREIGN KEY to user(id). Empty for a QR self check-in. CHECK (must be filled in with the teacher's id when source is teacher). Same organisation: FOREIGN KEY (recorded_by_user_id, organisation_id) to user(id, organisation_id), checked only when filled in | 2 |
| recorded_at | TEXT | yes | NOT NULL, date and time in UTC, `YYYY-MM-DD HH:MM`, CHECK (real date and time) | 2027-01-11 19:04 |

An attendance record can only point to a session, student and recording teacher of its own organisation. The "same organisation" links above make the database reject a record that mixes organisations.

Extra rule: the pair (id, organisation_id) is UNIQUE. This lets the audit log check that an attendance record it mentions belongs to the same organisation as the log entry.

### audit_log

A history of who did what, and when. Copied from the current app. It holds no personal data: only ids, action names and status changes. Rows are never deleted or changed.

| Field | Type | Required? | Rules (constraints) | Example |
|---|---|---|---|---|
| id | INTEGER | yes | PRIMARY KEY | 1 |
| organisation_id | INTEGER | yes | NOT NULL, FOREIGN KEY to organisation(id). The organisation the action happened in | 1 |
| user_id | INTEGER | no | FOREIGN KEY to user(id). The admin or teacher who did it, if any. Same organisation: FOREIGN KEY (user_id, organisation_id) to user(id, organisation_id), checked only when filled in | 2 |
| platform_owner_id | INTEGER | no | FOREIGN KEY to platform_owner(id). Filled in when the platform owner did it. CHECK (user_id and platform_owner_id cannot both be filled in) | 1 |
| action | TEXT | yes | NOT NULL, CHECK (1 to 60 characters) | attendance.update |
| class_id | INTEGER | no | FOREIGN KEY to class(id). The class the action was about, if any. Same organisation: FOREIGN KEY (class_id, organisation_id) to class(id, organisation_id), checked only when filled in | 1 |
| session_id | INTEGER | no | FOREIGN KEY to session(id). The session the action was about, if any. Same organisation: FOREIGN KEY (session_id, organisation_id) to session(id, organisation_id), checked only when filled in | 1 |
| attendance_id | INTEGER | no | FOREIGN KEY to attendance(id). The attendance record the action was about, if any. Same organisation: FOREIGN KEY (attendance_id, organisation_id) to attendance(id, organisation_id), checked only when filled in | 1 |
| student_id | INTEGER | no | FOREIGN KEY to student(id). The student the action was about, if any. Same organisation: FOREIGN KEY (student_id, organisation_id) to student(id, organisation_id), checked only when filled in | 1 |
| before | TEXT | no | The value before the change, as text | {"status": "absent"} |
| after | TEXT | no | The value after the change, as text | {"status": "present"} |
| timestamp | TEXT | yes | NOT NULL, date and time in UTC, `YYYY-MM-DD HH:MM:SS`, CHECK (real date and time) | 2027-01-11 19:04:31 |

Both user_id and platform_owner_id are empty when nobody logged in did the action, for example a QR self check-in.

No UNIQUE rule apart from the id, on purpose (`tools/check_db.py` asks about this): every row is a separate event, and the same person can do the same action to the same record more than once, even in the same second, for example marking a student absent and then present again. Each of those must be kept.

An audit log entry can only point to a user, class, session, attendance record and student of its own organisation. The "same organisation" links above make the database reject an entry that mixes organisations. The platform owner is not part of any organisation, so platform_owner_id has no such check.

## Relationships

- One organisation has **one admin** and **many teachers** (both stored in `user`). Each user belongs to exactly one organisation.
- One organisation has many students. Each student record belongs to exactly one organisation. A person who is a student in several organisations has a separate record in each one.
- One country is the nationality of many students. Each student has exactly one nationality (one country).
- One organisation runs many classes. Each class belongs to exactly one organisation.
- One teacher runs many classes. Each class has exactly one teacher, and optionally one co-teacher.
- A student can be in many classes, and a class has many students. Each link is one `enrolment` row. The class and the student must belong to the same organisation, and the enrolment records that organisation.
- A weekly class runs on many dates (sessions). A one-off class runs on exactly one.
- A session records the organisation of its class, and must match it.
- One session has many attendance records, at most one per student. An attendance record's session, student and recording teacher must all belong to the same organisation, and the record stores that organisation.
- One student has many attendance records. An attendance record can exist without a student only while a QR check-in from someone not yet on file waits for a teacher to accept it.
- If the same user is involved with two organisations, they have a separate record in each one with different email addresses.
- One organisation has many audit log entries. An audit log entry may point to the user or platform owner who did it, and to the class, session, attendance record or student it was about. The user, class, session, attendance record and student must belong to the entry's organisation.
- One time zone is used by many organisations. Each organisation has exactly one time zone from the official list.
- A session's date must fit its class: within the class's dates, on its weekday for a weekly class, and on its first date for a one-off class.

## The delete rule (my decision, with my reason)

If someone deletes an organisation, teacher, student or class that still has connected records:

- [x] **RESTRICT**: block the delete. The record stays and is marked **inactive** instead.
- [ ] **CASCADE**: delete the connected records too, silently.
- [ ] **SET NULL**: keep the connected records but empty their link (the link column must then allow NULL).

**I chose:** RESTRICT, for organisations, teachers (and admins), students and classes.

**Because:** Historical data need to be kept for reporting. Mark the record inactive.

The same reason covers the links between them:

- **Taking a student out of a class:** the enrolment is kept and **marked ended** (its `end_date` is filled in), never deleted.
- **Cancelling a session:** the session is kept, with its status set to **cancelled**.
- **Attendance records:** these are **never deleted**, only corrected.
- **Countries:** a country is **never deleted**. The table is filled with all countries. RESTRICT blocks any attempt to delete a country that students point to.
- **Audit log:** entries are **never deleted**. Because: data need to be kept for historical auditing and reporting. RESTRICT also applies to every link from the audit log, so nothing it points to can be deleted.
- **Rejected QR check-ins:** kept, with their status set to **rejected**.
- **Time zones:** **RESTRICT**. A time zone that organisations point to cannot be deleted. The table is filled with all official time zone names.

**Who enforces "never deleted":** the database's RESTRICT rule only blocks a delete while other records still point to the record. A record that nothing points to (for example a student added by mistake, an attendance row or an audit log entry) is protected by the app instead: the app offers no way to delete these records, only to mark them inactive, ended, cancelled, rejected or corrected. Decision: leave this to the app.

## Diagram

GitHub draws this as a picture when you view the file. `"CLASS"` is written in quotes because newer versions of Mermaid (the diagram tool) treat a bare `CLASS` as a reserved word and stop drawing.

```mermaid
erDiagram
    ORGANISATION ||--o{ USER : "has admin and teachers"
    TIME_ZONE ||--o{ ORGANISATION : "is the time zone of"
    ORGANISATION ||--o{ STUDENT : "registers"
    ORGANISATION ||--o{ "CLASS" : "runs"
    ORGANISATION ||--o{ ENROLMENT : "owns"
    ORGANISATION ||--o{ SESSION : "owns"
    ORGANISATION ||--o{ ATTENDANCE : "owns"
    COUNTRY ||--o{ STUDENT : "is nationality of"
    USER ||--o{ "CLASS" : "teaches"
    USER |o--o{ "CLASS" : "co-teaches"
    "CLASS" ||--o{ ENROLMENT : "has"
    STUDENT ||--o{ ENROLMENT : "is enrolled through"
    "CLASS" ||--|{ SESSION : "runs on"
    SESSION ||--o{ ATTENDANCE : "records"
    STUDENT |o--o{ ATTENDANCE : "attends"
    USER |o--o{ ATTENDANCE : "recorded by"
    ORGANISATION ||--o{ AUDIT_LOG : "keeps"
    USER |o--o{ AUDIT_LOG : "did"
    PLATFORM_OWNER |o--o{ AUDIT_LOG : "did"
    "CLASS" |o--o{ AUDIT_LOG : "is about"
    SESSION |o--o{ AUDIT_LOG : "is about"
    ATTENDANCE |o--o{ AUDIT_LOG : "is about"
    STUDENT |o--o{ AUDIT_LOG : "is about"

    PLATFORM_OWNER {
        int id PK "always 1, only one owner"
        text name
        text email UK "lowercase, email format"
        text password_hash
        int must_change_password "0 or 1"
    }
    ORGANISATION {
        int id PK
        text name UK "not case sensitive"
        int time_zone_id FK "id of an official time zone"
        text privacy_contact_email "lowercase, email format"
        int active "0 or 1"
        text class_label
        text teacher_label
        text student_label
        text class_label_plural
        text teacher_label_plural
        text student_label_plural
        text created_at "YYYY-MM-DD"
    }
    USER {
        int id PK
        int organisation_id FK
        text name
        text email UK "lowercase, email format, unique across the platform"
        text password_hash
        text role "admin or teacher, one active admin per organisation"
        int active "0 or 1"
        int must_change_password "0 or 1"
        text mobile UK "E.164, unique across the platform"
        text created_at "YYYY-MM-DD"
    }
    STUDENT {
        int id PK
        int organisation_id FK
        text name
        text mobile "E.164, unique per organisation"
        text email "lowercase, email format, unique per organisation"
        int nationality FK "id of a country"
        int active "0 or 1"
        text created_at "YYYY-MM-DD"
    }
    COUNTRY {
        int id PK
        text name UK
        text code UK "ISO two-letter code, e.g. SO"
    }
    TIME_ZONE {
        int id PK
        text name UK "official name, e.g. Europe/Dublin"
    }
    "CLASS" {
        int id PK
        int organisation_id FK
        int teacher_id FK "same organisation as the class"
        int co_teacher_id FK "optional, same organisation, not the teacher"
        text name
        text description
        text class_type "one-off or weekly"
        int weekday "1 to 7, required for weekly and matches first_date, empty for one-off"
        text start_time "HH:MM"
        int duration_minutes "more than 0"
        text first_date
        text end_date "optional, not before first_date, equals first_date for one-off"
        int late_after_minutes "0 or more"
        int qr_checkin_enabled "0 or 1"
        int checkin_opens_before_minutes "0 or more"
        int checkin_closes_after_minutes "0 or more"
        int active "0 or 1"
        text created_at "YYYY-MM-DD"
    }
    ENROLMENT {
        int id PK
        int organisation_id FK "same as the class and the student"
        int class_id FK
        int student_id FK "one open enrolment per class"
        text start_date
        text end_date "empty means still enrolled, not before start_date"
    }
    SESSION {
        int id PK
        int organisation_id FK "same as the class"
        int class_id FK
        text date "one per class per date, trigger checks it fits the class"
        text starts_at "UTC"
        text status "scheduled or cancelled"
        text qr_token UK "optional"
    }
    ATTENDANCE {
        int id PK
        int organisation_id FK "same as the session, student and recorder"
        int session_id FK
        int student_id FK "optional, same organisation, one per session"
        text submitted_name
        text submitted_mobile "E.164, required for self check-in, once per session"
        text status "present, late, absent, excused or rejected"
        text source "teacher or self"
        int enrolled "0 or 1"
        int recorded_by_user_id FK "required when source is teacher, same organisation"
        text recorded_at "UTC"
    }
    AUDIT_LOG {
        int id PK
        int organisation_id FK
        int user_id FK "optional, same organisation"
        int platform_owner_id FK "optional, not together with user_id"
        text action
        int class_id FK "optional, same organisation"
        int session_id FK "optional, same organisation"
        int attendance_id FK "optional, same organisation"
        int student_id FK "optional, same organisation"
        text before
        text after
        text timestamp "UTC, never deleted"
    }
```

## Decided

These came up in the interview and are now decided.

- **Logging in:** a user email is unique across the entire platform, so the same user email cannot belong to two organisations. Decision: if a user is part of more than one organisation, they must be registered with a separate email address. A student email is unique per organisation, so can exist in more than one organisation.
- **Audit log:** the current app keeps a history of actions (who did what, and when). It wasn't covered in the interview. Keep it? Decision: keep it.
- **Created dates:** the current app records when each organisation, user, student and class was created. They weren't covered in the interview. Decision: maintain all.
- **Plural labels:** should each organisation also store plural words, e.g. "Students" and "Attendees", for page headings? Decision: yes, store plural labels.

## What I changed after testing

Fill this in as you go. It is great material for the "design decisions" section of your CA2 write-up.

| Date | What I changed | Why (what testing showed me) |
|---|---|---|
| 29/11/2026 | Added integer primary key to time_zone table | Table was created without an integer primary key and used the name field. Best practice is to us an integer primary key |
| 10/12/2026 | Date, time and date-time CHECK rules now use `IS` instead of `=` (migration `005_strict_date_checks.sql`) | `tests/test_constraints.py` showed the database accepted values it could not read as a date, such as `tomorrow`, `2026-13-01` and `9:00`. SQLite treats a CHECK that works out as NULL as passing. Real dates were always stored correctly by the app, so no data was affected |
| 11/12/2026 | Kept foreign-key checking switched on for every app connection, in one place: the connection listener in `app/extensions.py`. Tests prove it is on (`tests/test_infra.py`) and that every FOREIGN KEY and RESTRICT rule rejects bad data (`tests/test_constraints.py`) | Testing showed that SQLite switches foreign-key checking off on every new connection. On a plain connection, a student whose nationality points at country 999, which does not exist, was accepted, and RESTRICT would not block a delete either. With `PRAGMA foreign_keys = ON` the same row is rejected. A declared rule is not an enforced rule unless every connection switches it on |
