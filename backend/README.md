# Python attendance backend: login and course permissions

This stage adds Argon2 password hashing, 30-minute bearer sessions, logout, password changes,
student/professor access controls and course enrollment management. Generate fictional demo data with init_demo.py before first use. The demo database
contains 45 fictional students, five professors and eight courses. No live records are published.

## Professor dashboard

The visual dashboard is now at http://localhost:3000.
Start the server with **Start Backend.cmd**, then log in as P001 with the password you set.
Use the sidebar to review attendance, manage enrollment and control class sessions.

The interface is in ../frontend and uses HTML, CSS and JavaScript; the server remains Python.
The frontend calls the same protected APIs described below.
Tokens stay in page memory; a page reload requires signing in again.
The API testing page remains at http://localhost:3000/docs.

For the dashboard guide, see ../frontend/README.md.
Optional browser tests: install requirements-ui.txt, then run check_frontend.py.
Browser tests use a temporary database copy and save screenshots in test-artifacts.

## ESP32 attendance demo

Use a test database with an active test student enrolled in the demo course,
an active beacon registered to the classroom, and an active session with an
open attendance window. From the repository root in PowerShell, register the
advertised token against that test student's university ID:

```powershell
& .\backend\.venv\Scripts\python.exe .\backend\register_ble_token.py TEST001 TAGLESS_TEST_001
```

Replace `TEST001` with the actual demo account's university ID. In the
backend environment, set `TAGLESS_DEVICE_KEY_1` to the scanner's secret
if its beacon ID is 1. Use the real beacon ID in the variable name and
configure the same secret in the scanner. Set `HOST=0.0.0.0` for a demo
on a trusted LAN. The default port is 3000.

The scanner sends `POST /api/detections` to the backend PC's LAN address.
Send the device secret in the `X-Device-Key` header and JSON such as
`{"beacon_id":1,"student_token":"TAGLESS_TEST_001","rssi":-62}`.
`observed_mac` is optional diagnostic data. The backend assigns the
timestamp. Send the same token twice during the check-in window and
verify that one attendance row appears in the professor dashboard.
The API reports `attendance_recorded` and then `duplicate_detection`.

## Step 1: set your passwords locally

Double-click **Set Password.cmd** in Software Engineering.
Enter an existing university ID, then a password of 12 to 128 characters.
Typing the password is hidden. Enter it again to confirm.

Useful existing IDs:

| Account | University ID | Role |
| --- | --- | --- |
| Demo Student Three | S1003 | STUDENT |
| Demo Student Four | S1004 | STUDENT |
| Professor A (sample account) | P001 | PROFESSOR |

Run the tool separately for each account you want to test.
No shared default password was created. Accounts without a password cannot log in.
This tool is for the trusted person operating the local server; it can reset any existing account.
It does not create users or change roles. Password resets revoke all sessions for that account.

PowerShell alternative, from backend:

~~~powershell
.\.venv\Scripts\python.exe set_password.py --id S1003
~~~

## Step 2: log in and test

Double-click **Start Backend.cmd** if the server is not already running.
Open http://localhost:3000/docs and click **Authorize**.

- username: your university ID, such as S1003 or P001
- password: the password you just set
- Leave client_id and client_secret empty.

Click Authorize, then Close.
Try GET /api/auth/me to verify your account and role.
Use Try it out, then Execute on any endpoint.

A login lasts 30 minutes. POST /api/auth/logout revokes the current token.
POST /api/auth/change-password requires your current password and revokes all sessions.
After logout or password change, sign in again through Authorize.
Swagger's own Logout button only clears its local token; use the API logout endpoint to revoke it on the server.

The documentation loads Swagger UI from a CDN. Internet may be needed for that page.
Direct API requests work locally.

## Step 3: enroll students

Sign in as P001, the professor who owns sample course 1.
GET /api/courses lists courses you can manage.
GET /api/courses/1/students shows the current roster.

POST /api/courses/1/enrollments with this JSON to enroll Demo Student Three:

~~~json
{"university_id": "S1003"}
~~~

Repeat with S1004 for Demo Student Four. Repeated requests do not create duplicate enrollments.
Use the same endpoint with another student's university ID to enroll more of your 45 students.

PATCH /api/courses/1/enrollments/4 uses the internal user_id from the roster, not the university ID.
Its JSON is {"status": "DROPPED"} or {"status": "ACTIVE"}.
Dropping a student preserves existing attendance records.

No students were automatically enrolled by this update. The sample course initially has 2 enrollments.
Student accounts without enrollment or recorded attendance see empty course/session/attendance lists.
After enrolling, sign in as the student and use GET /api/me/attendance.

## Permissions

| Endpoint | Student | Professor | Admin |
| --- | --- | --- | --- |
| /api/auth/me | Own profile | Own profile | Own profile |
| /api/students | Forbidden | Students in own courses | All active students |
| /api/courses | Enrolled courses or own recorded history | Own courses | All courses |
| /api/sessions | Enrolled course sessions or own recorded history | Own course sessions | All sessions |
| /api/sessions/{id}/attendance | Own row only | Own course roster | Any roster |
| /api/sessions/{id}/summary | Forbidden | Own courses | Any course |
| /api/me/attendance | Own attendance | Forbidden | Forbidden |
| Course enrollment controls | Forbidden | Own courses | Any course |

Admin support exists in code, but this update does not create or promote an admin account.
Do not change a student's role to PROFESSOR just to test professor access; use P001.

Health, homepage and API documentation remain public. Data routes require login.
Missing or expired authentication returns 401; disallowed roles return 403.
Inaccessible course/session IDs return 404.

## Passwords and sessions

Passwords are stored only as salted Argon2 hashes.
Session tokens are randomly generated; only their SHA-256 digests are stored in auth_sessions.
Raw tokens are returned once by login, not logged or persisted in the database.
Keep tokens private.

The server checks account activity and role on every authenticated request.
Login and password-verification requests are limited to 10 per client address per minute.
The limiter is per process and resets on restart; use shared rate limiting for a future multi-worker deployment.
This is still a local prototype bound to 127.0.0.1. A network deployment also needs HTTPS and deployment hardening.

## Attendance behavior

### ESP32 detection submission

`POST /api/detections` accepts this JSON without a dashboard login:

```json
{"beacon_id": 1, "rssi": -35, "tag_id": "6a:b4:15:19:61:d3"}
```

Register the tag in the intended student's `users.device_hash` field (colon-separated
MAC address; matching ignores case). Do not assign the example tag to an arbitrary student.
The beacon must exist in `beacons` with status ACTIVE. Its classroom must have exactly
one ACTIVE class session, and the student must have ACTIVE enrollment in that course.
Start the session from the professor dashboard before testing.

Accepted detections create `detection_logs` rows and mark the first attendance PRESENT
with verification method BLE. Repeated packets update the last detection reference and
preserve the original entry time and attendance status. Manual records, recorded movements
and final exits take precedence; these packets are logged as REJECTED without changing attendance.
Unknown tags/beacons, missing or ambiguous active sessions, invalid payloads and unenrolled
students return errors without inserting a log (the log schema requires resolved IDs).
BLE ingestion enforces the scheduled check-in window and classifies initial arrivals as present or late.
RSSI proximity and automatic entry/exit movements are not implemented. Session activation is manual.

To allow an ESP32 on your local network to connect, set `HOST=0.0.0.0` in `backend/.env`
and restart **Start Backend.cmd**. Use `http://<computer-Wi-Fi-IPv4>:3000/api/detections`
in the ESP32 firmware, with `Content-Type: application/json`. Find the computer address
with `ipconfig`; the ESP32 must be able to reach that computer over Wi-Fi. If Windows
Firewall blocks the request, allow the backend's TCP port 3000 on your private network.
The default HOST remains 127.0.0.1. This hardware endpoint is unauthenticated and is
intended for a trusted local prototype network; deployment requires device authentication.

Entry and exit values are returned as stored. Null means no recorded time.
BLE detections create attendance entries as described above; movements remain manual.

Missing records are PENDING until completion, then inferred ABSENT.
Cancelled sessions use NOT_APPLICABLE for missing records.
The roster combines active enrollments and students with recorded attendance.
All inferred values are calculated at read time, not written.

The schema does not preserve historical enrollment intervals. Changing enrollments can affect
inferred historical rosters; official historical reporting needs session roster snapshots.
Do not treat newly inferred historical absences as finalized official attendance.

## Files and checks

- app.py: API routes and input validation
- sessions.py: class-session creation, booking checks and lifecycle actions
- auth.py: passwords, bearer sessions and throttling
- permissions.py: course ownership and student visibility
- db.py: connections; read-only by default, explicit transactions for writes
- main.py: startup and .env loading
- set_password.py: trusted local account setup/reset
- init_auth.py: backup and additive auth table migration
- check_db.py: database validation
- tests/test_api.py: reporting, authentication and authorization tests

Double-click **Check Backend.cmd**, or from backend:

~~~powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe check_db.py
~~~

Tests use temporary databases. They do not set passwords or enroll students in your real database.
Two upstream test-client deprecation warnings may appear; all assertions still run.

A pre-authentication database backup is saved in ../backups.
The prior Python source is archived in ../archive/python-before-auth.zip.
The previous JavaScript source is archived separately.

.env controls PORT and DATABASE_PATH; relative paths resolve from backend.
Restore the environment on another machine with:

~~~powershell
py -3.14 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
~~~

For an older database without auth_sessions, run init_auth.py once before starting.
Do not rerun migration just to start the server.

## Step 4: manage class sessions

Sign in as P001 (or the professor who owns the course).
A course is a subject; a session is one meeting of that course.

1. GET /api/courses to find your course_id.
2. GET /api/classrooms to find a classroom_id.
3. POST /api/sessions with your schedule. For example:

~~~json
{
  "course_id": 1,
  "classroom_id": 1,
  "session_date": "2026-09-25",
  "start_time": "10:00",
  "end_time": "11:30",
  "late_after_minutes": 10,
  "attendance_window_before_minutes": 10,
  "attendance_window_after_minutes": 20
}
~~~

Choose the intended date and time. The response has status 201 and contains the new session_id.
Use that returned ID in the following requests; existing sample session 1 is already completed.

4. POST /api/sessions/{session_id}/start to change SCHEDULED to ACTIVE.
5. GET /api/sessions/{session_id}/attendance or /summary to inspect it.
6. POST /api/sessions/{session_id}/close to change ACTIVE to COMPLETED.

For a planned meeting that will not happen, POST /api/sessions/{session_id}/cancel changes
SCHEDULED to CANCELLED. Active sessions must be closed, not cancelled.
A session with attendance records cannot be cancelled.
Completed/cancelled sessions cannot be reopened by these endpoints.

Repeating the same successful start/close/cancel returns the same state without duplicate writes.
Invalid transitions or booking conflicts return 409.
Students cannot create, start, close or cancel sessions.

GET /api/sessions/{session_id} returns the full schedule and attendance-rule settings.
Students can read details only for sessions they are allowed to access.
GET /api/classrooms is restricted to professors/admins and excludes Wi-Fi identifiers.

### Scheduling rules

- Times use local Asia/Seoul wall-clock time, in HH:MM or HH:MM:SS format.
- Each session begins and ends on the same date, and end must be later than start.
- Late threshold must be between zero and the session duration.
- Attendance windows must be between zero and 240 minutes.
- Scheduled/active bookings cannot overlap for the same course, classroom or professor.
- Adjacent bookings are allowed.
- Only one session can be ACTIVE for a course, classroom or professor at a time, regardless of scheduled date.
- Course/date/start-time combinations remain unique, including cancelled or completed records.
- Start and close are manual at this prototype stage; the server does not enforce the current clock or automatically start/end a class.
- The stored attendance-window and late-threshold settings will be used by the later BLE-processing stage.

Closing updates the session status only. It does not create absence records, classify early departures,
fill exit times, or overwrite existing attendance. The existing summary infers missing students as absent
after completion, using the current roster. Historical roster snapshots and attendance finalization remain future work.


## Next stage

Further BLE signal validation, automatic entry/exit processing, attendance finalization and professor
attendance corrections with an audit history remain to be implemented.

Reference: https://fastapi.tiangolo.com/tutorial/security/



## Classroom movement history

Active sessions support professor-recorded first entry, temporary exit and re-entry from the Attendance table. The original first-entry time stays fixed across re-entries. Attendance status (present/late) is separate from movement state. First entries are classified against the scheduled start and late threshold using the server local time zone.

POST /api/sessions/{session_id}/students/{student_id}/movements accepts action ENTRY or EXIT and a unique request_id (16?100 letters, digits, underscores or hyphens). Staff must own the course; students cannot submit manual movements. Duplicate request IDs replay the original result; invalid state transitions are rejected. New movements have server timestamps with time-zone offsets and a MANUAL source.

Closing the session reclassifies each final unreversed temporary exit as FINAL_EXIT and stores that departure time as attendance.exit_time. Earlier temporary exits and re-entries remain in order. If no departure was recorded, closing does not invent an exit timestamp. Completed historical sessions are not backfilled. The API exposes movements, movement_state, temporary_exit_time, last_reentry_time and final_exit_time in attendance reports, including the student personal report.

Startup creates the additive attendance_movements table if missing. BLE detection submission is supported as described above; signal filtering and automatic movement capture are not implemented. The Android UI still shows the first-entry and final-exit fields; the detailed movement timeline is currently in the professor web dashboard.


## Student attendance history

Click a student name in either the roster or attendance table to open a read-only history dialog. GET /api/students/{student_id}/attendance-history uses the internal student ID and requires a professor or administrator. Professors see only their own courses, even when a student attends other professors courses. Dropped or inactive students retain saved records. Students cannot use this staff endpoint.

History includes session date/course/status, attendance status, original entry and final exit, recorded/inferred labels and movement timelines. The summary counts completed sessions only. Missing records are inferred using current active enrollment, consistent with existing attendance reports; historical enrollment snapshots are not available. Scheduled/active and cancelled sessions remain visible but are excluded from completed-session counts. No personal credentials or device identifiers are returned.

## Administrator workspace

Open http://localhost:3000/admin after starting (or restarting) the backend.
For the first administrator, run **Create Admin.cmd** from the project folder.
It prompts for a new, separate university ID, name and password (12–128 characters).
It never promotes existing users and refuses to bootstrap when an active admin exists.
Additional admins can be created through Accounts. No default credentials are installed.

The admin workspace provides searchable account, course, classroom and beacon lists;
create/edit forms; account activation/deactivation; password resets; professor assignment;
student device-tag assignment; campus overview counts; and the latest 100 admin audit events.
Dedicated Professors and Students views provide account editing and password resets.
Enrollment, Class sessions and Attendance reports are available directly inside the admin
workspace with the same sign-in. Admins can enroll/drop/reinstate students, schedule and
start/close/cancel meetings, review session attendance and inspect individual student history.
Student history also works for students not yet enrolled (an empty history is shown).
Records with history are preserved: there is no destructive delete action.

All `/api/admin/*` endpoints require an active ADMIN bearer session. Account changes that
affect credentials, university ID, role or active status revoke existing sessions. The last
active admin cannot be demoted or deactivated. Accounts with course/enrollment/attendance
links cannot change role; professors must have courses reassigned before deactivation.
Password hashes never appear in account responses. Passwords and device identifiers are
excluded from audit change details. Audit events cover this management API, initial admin creation, and admin enrollment and
session changes. Professor actions retain their existing behavior.
The additive `admin_audit` table is created automatically at startup.

Verification:
```powershell
.\.venv\Scripts\python.exe -m pytest -q tests
.\.venv\Scripts\python.exe check_admin_frontend.py
```
The browser check uses installed Microsoft Edge and a temporary copy of the database.
The real database and accounts are not changed by these checks.

### Attendance decisions and student summaries
Student detail pages show total non-cancelled sessions, completed sessions, attended,
late, absent, attendance rate, suspected-cheating flags and professor-marked absences.
Attendance counts and rate use completed meetings; attended includes PRESENT, LATE,
and LEFT_EARLY. Excused meetings remain in the rate denominator. Flags and explicit
professor absences count the latest recorded decision across the displayed history.
Missing reasons are displayed as unknown, never inferred from a manual record.

`PUT /api/sessions/{session_id}/students/{student_id}/decision` accepts `status`,
`suspected_cheating` (boolean) and a required 3–1000 character `reason`. Only staff
with course access can write decisions for ACTIVE/COMPLETED meetings. Admins can
use Record decision on the student page. Each save preserves a decision event with
actor identity and role in the additive attendance_decisions table. Cheating flags
represent suspected misconduct, not a confirmed finding. Entry/exit times are preserved.

Account names in Accounts now link to individual account course lists. Students see
all enrollment rows (dropped memberships are labeled and excluded from the active
course count); professors see assigned courses; admins have no personal course list.
`GET /api/admin/users/{identifier}/courses` is administrator-only. Selecting a student
course filters its attendance summary and history to that course. Course detail pages
also show session history with links to session attendance. Account and course views
support browser Back/Forward and direct fragment URLs after sign-in.

## Administration tools

The sidebar is grouped into People, Academics, Attendance and System.

- **Accounts / Courses:** search plus role/access filters for accounts and professor,
  semester and academic-year filters for courses.
- **Semesters:** create, archive and restore semesters. Course forms register their term
  automatically. Close active meetings before archiving. Archived terms remain readable;
  schedule, enrollment, attendance-decision, movement, detection and correction writes
  are blocked. Courses with meetings cannot move to a different semester: create a new
  offering with a unique course code instead (for example JAVA-2027-SPRING).
- **Bulk tools:** enroll up to 500 active student IDs in a transaction, or import up to
  500 accounts from a UTF-8 CSV smaller than 250 KB. Exact CSV header:
  `university_id,full_name,role,password`. Import shows a preview without passwords.
  Duplicate/existing IDs fail the entire import; existing accounts are never overwritten.
  Imported accounts must be active, have a 12–128 character password and no device tag.
- **Correction requests:** students submit requests through `/corrections`; professors
  can review only their own courses and admins can review all courses. A student can
  have one pending request per completed meeting. Both request and review require a
  reason. Approved requests update attendance with MANUAL verification and append a
  decision record, preserving entry/exit times and any existing suspected-cheating flag.
  Rejected requests do not change attendance. Reviews are final for that request.
- **Report exports:** filter by course, student and date range; download CSV or preview
  the report and choose Print / save as PDF. Formula-like CSV cells are escaped. Reports
  include inferred status, latest decision reason, recorder, suspected-cheating flags
  and explicit professor-marked absences. PDF uses the browser's print dialog.
- **Account security:** view active-session counts, revoke all sessions, or require a
  password change. Admin-set account passwords and imports require a new password on
  next sign-in. Restricted sessions may only read their own identity/security requirement,
  change their password or sign out. A successful password change revokes every session.
  The web professor dashboard, admin panel and `/corrections` provide the password-change
  form. Android users can complete required changes through `/corrections` before using
  the existing Android app. Existing account passwords are not changed by this upgrade.
- **Device monitoring:** displays the latest stored detection per beacon, configured
  status, and RECENT (within five minutes), STALE, NEVER REPORTED or unknown time.
  This is packet activity, not a heartbeat or proof of online/offline state. Legacy
  timestamps without an offset are labeled TIMEZONE UNKNOWN.

### Historical attendance rosters

Completed-session rosters are saved before any API enrollment change and when a meeting
closes. Saved rosters may include a student who subsequently drops the course; their
history remains available. New enrollments no longer create inferred historical absences
in those completed meetings. Existing completed meetings without snapshots use the current
roster until it is first preserved. Earlier enrollment intervals cannot be reconstructed
from the old schema; a newly captured legacy roster is a baseline, not proof of original
membership. No attendance results or timestamps are invented by this migration.

New storage is additive: academic_terms, account_security, session_roster_snapshots,
session_roster_members and correction_requests. Keep the pre-upgrade database backup.

The professor dashboard now exposes the existing attendance-decision API through its
Manual attendance form. Omitting `suspected_cheating` (or sending null) preserves the
latest flag; send true or false explicitly when recording or clearing a flag. Status,
recorder and reason are appended to attendance_decisions; no timestamps are invented.


## Professor workspace upgrade

The professor dashboard now opens on Today with assigned-course counts, today's meetings,
active meetings and pending objections. Start, inspect or close a meeting from this view.
My courses opens course details, roster, meeting history and course-specific student
attendance dialogs. Objections can be approved or rejected without a second sign-in;
a professor response is required and visible to the student through /corrections.
Course reports support student, date and status filters, CSV downloads and browser
Print / save PDF. `/api/professor/courses` and `/api/professor/export-attendance` enforce
staff roles and course ownership. Admin export endpoints remain admin-only.

Live attendance polls every ten seconds while the page is visible and live updates are
checked. It does not overwrite unsaved form work or open dialogs/movement timelines.
Polling refreshes report totals and pending objections, and reports failures explicitly.
The displayed check-in clock is aligned to a server timestamp and uses Asia/Seoul.
The professor still starts and closes meetings manually; scheduled end times do not
close sessions automatically.

### Enforced BLE attendance window

BLE check-in requires an ACTIVE session plus a server time inside the stored window.
New defaults are 10 minutes before and 20 minutes after the scheduled start: a 10:00
meeting permits check-in from 09:50 through 10:20 (boundary instants included). The
professor must activate the meeting first. Initial arrivals after the configured late
threshold (default 10 minutes after start) are classified LATE. At the exact threshold
instant they are still PRESENT. Existing meetings retain their stored settings.
Detections outside the window are logged REJECTED when identifiers can be resolved;
they do not create or alter attendance, including after-window repeat packets. The API
returns the rejection reason and window state. Manual decisions, recorded movements and
final exits continue to take precedence. Manual corrections can be made outside the BLE
window for active or completed meetings, with an audit reason. Hardware scanning and
signal-proximity validation still require real-device integration and classroom testing.

## Student web panel

Open http://localhost:3000/student and sign in with an existing active STUDENT account.
No accounts or passwords are created or changed by adding this panel. Administrators
can set/reset passwords through Accounts; required-password-change prompts are supported.

The panel provides Today, My courses, My attendance, My objections and My account.
Course details include professor name/ID, semester, the student's enrollment state,
classroom meetings/check-in windows and personal attendance for that course. Summary
cards show completed/total meetings, attended, late, absent, excused, attendance rate,
professor-marked absences and suspected-cheating flags. Only the student's records are
returned; classmates' names, rosters, identifiers and attendance are not exposed.

`GET /api/me/courses`, `/api/me/meetings` and `/api/me/profile` require STUDENT access and
always use the signed-in user ID. Extra query IDs cannot select another account. The
profile returns only a device-registration boolean, never the registered device tag.
`/api/me/attendance` now includes the student's latest decision reason, recorder and
flags, preserving its existing fields for the Android app. Course/session ownership
and roster permissions still apply to all endpoints.

Students can filter their attendance by course/date/status, download a personal CSV or
Print / save PDF. Summary cards cover the full selected view; filters affect the table
and CSV. Objections can be submitted from completed, unarchived meetings and tracked
through PENDING, APPROVED or REJECTED, including the professor response. The panel calls
the same existing correction workflow used by professor and admin panels. It cannot
mark attendance directly: classroom detections and authorized staff decisions remain
the attendance sources. My account supports password changes that revoke all sessions.

The student workspace polls every 15 seconds while visible, without replacing open
forms, dialogs or expanded movement history. Tokens remain in page memory. Reloads
require sign-in. Browser verification uses a temporary database and tests role blocking,
course scoping, objections through approval/rejection, CSV/PDF, layouts at 320/390/760px,
password changes (including required changes), session revocation and logout.

```powershell
.\.venv\Scripts\python.exe check_student_frontend.py
```
