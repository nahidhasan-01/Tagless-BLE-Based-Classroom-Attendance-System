# Python attendance backend: login and course permissions

This stage adds Argon2 password hashing, 30-minute bearer sessions, logout, password changes,
student/professor access controls and course enrollment management. Generate 45 fictional students and professor P001 with init_demo.py. See the root README for first-time setup. The generated database is ../Attendance_Updated.db.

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

POST /api/courses/1/enrollments with this JSON to enroll Joy:

~~~json
{"university_id": "S1003"}
~~~

Repeat with S1004 for Karim. Repeated requests do not create duplicate enrollments.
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

Entry and exit values are returned as stored. Null means no recorded time.
No automatic BLE events are created at this stage.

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
  "attendance_window_before_minutes": 15,
  "attendance_window_after_minutes": 30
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

BLE detection validation, entry/exit processing, attendance finalization and professor
attendance corrections with an audit history remain to be implemented.

Reference: https://fastapi.tiangolo.com/tutorial/security/



## Classroom movement history

Active sessions support professor-recorded first entry, temporary exit and re-entry from the Attendance table. The original first-entry time stays fixed across re-entries. Attendance status (present/late) is separate from movement state. First entries are classified against the scheduled start and late threshold using the server local time zone.

POST /api/sessions/{session_id}/students/{student_id}/movements accepts action ENTRY or EXIT and a unique request_id (16?100 letters, digits, underscores or hyphens). Staff must own the course; students cannot submit manual movements. Duplicate request IDs replay the original result; invalid state transitions are rejected. New movements have server timestamps with time-zone offsets and a MANUAL source.

Closing the session reclassifies each final unreversed temporary exit as FINAL_EXIT and stores that departure time as attendance.exit_time. Earlier temporary exits and re-entries remain in order. If no departure was recorded, closing does not invent an exit timestamp. Completed historical sessions are not backfilled. The API exposes movements, movement_state, temporary_exit_time, last_reentry_time and final_exit_time in attendance reports, including the student personal report.

Startup creates the additive attendance_movements table if missing. BLE detection submission, signal filtering and automatic movement capture are not implemented. The Android UI still shows the first-entry and final-exit fields; the detailed movement timeline is currently in the professor web dashboard.


## Student attendance history

Click a student name in either the roster or attendance table to open a read-only history dialog. GET /api/students/{student_id}/attendance-history uses the internal student ID and requires a professor or administrator. Professors see only their own courses, even when a student attends other professors courses. Dropped or inactive students retain saved records. Students cannot use this staff endpoint.

History includes session date/course/status, attendance status, original entry and final exit, recorded/inferred labels and movement timelines. The summary counts completed sessions only. Missing records are inferred using current active enrollment, consistent with existing attendance reports; historical enrollment snapshots are not available. Scheduled/active and cancelled sessions remain visible but are excluded from completed-session counts. No personal credentials or device identifiers are returned.
