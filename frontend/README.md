# Professor dashboard

Open http://localhost:3000 while **Start Backend.cmd** is running.
The Python server serves both the dashboard and its APIs. No Node.js or separate frontend server is needed.

## First use

1. If you have not set a professor password, run **Set Password.cmd** and enter **P001**.
2. Open http://localhost:3000 and sign in with P001 and your chosen password.
3. Select your course at the top of the page.
4. Use **Attendance**, **Students**, or **Class sessions** in the navigation.

This workspace accepts professor and admin accounts. It is not the student mobile app.

## Attendance

Select a class meeting to view its roster, statuses, entry times and exit times.
Search by name or university student ID. Scroll the table horizontally on narrow screens.

Counts come from the selected session, not all 45 student accounts.
"Inferred" means the result was calculated from the current roster and session status.
A dash means no time was recorded; it does not mean the student left at a particular time.
Automatic BLE collection is not implemented yet.

## Students

**Enroll student** accepts an existing university ID, such as S1003 or S1004.
**Drop enrollment** preserves existing attendance; **Reinstate** activates that enrollment again.

## Class sessions

**New session** opens the schedule form. Times use Asia/Seoul local time.
Attendance settings control the enforced BLE check-in window and late threshold.

- Start changes SCHEDULED to ACTIVE.
- Close changes ACTIVE to COMPLETED.
- Cancel applies only to a SCHEDULED session.
- Completed and cancelled sessions cannot be reopened.

The server checks permissions, valid schedules and booking conflicts.
Closing does not fill exit times or finalize attendance records.

## Login behavior

Tokens stay in page memory and are not saved to localStorage or sessionStorage.
Reloading the page requires signing in again. Server-side tokens expire after 30 minutes.
Use the sign-out button beside your name to revoke the current login.
Expired sessions return you to the login screen.
Password setup/reset remains the local Set Password tool; password changes are also available through /docs.

## Files

- index.html: page structure, forms and accessible labels
- assets/styles.css: desktop and mobile layout
- assets/app.js: UI state and calls to the Python API

All assets are local. No CDN or external font is required.
Database text is escaped before rendering. The frontend never opens the database directly.

## Verification

The browser check uses headless Microsoft Edge and a temporary copy of your database.
It does not change your real passwords, enrollments or sessions.

From the backend folder:

~~~powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-ui.txt
.\.venv\Scripts\python.exe check_frontend.py
~~~

Screenshots are saved in backend/test-artifacts.
The API and static asset tests run through **Check Backend.cmd**.

The Android student prototype remains separate. BLE scanning on phones, signal validation and real-hardware classroom verification remain ongoing work.


Administrator UI: `/admin` uses `admin.html`, `assets/admin.js` and `assets/admin.css`.
It shares branding with the professor workspace. See the backend README for first-admin
setup, API permissions and verification instructions.

Admin suite additions: `assets/admin-operations.js` provides semesters, bulk enrollment,
CSV import with preview, correction review, CSV/print-to-PDF reports, account security and
last-detection monitoring. `assets/password-change.js` supplies required password changes
for admin, professor and correction workspaces. `corrections.html` / `assets/corrections.js`
provide a role-aware student/professor correction workflow at `/corrections`.
The admin browser check exercises these workflows using a temporary database, and saves
a PDF artifact to backend/test-artifacts/admin-report.pdf.

### Admin presentation
`assets/admin-polish.css` and `assets/admin-polish.js` retain the existing blue palette
while increasing text contrast, emphasizing account/course links and adding labeled status
badges. Sidebar sections use native keyboard-accessible disclosures. On screens up to
760px, tables become labeled record cards; secondary cells expand through Show more details.
The same cells and controls remain in the DOM, preserving existing actions and links.
Desktop tables and print/PDF exports retain their normal column layouts. No account or
attendance data is modified by this presentation update.

### Professor manual attendance
The Attendance view includes a Manual attendance section for ACTIVE and COMPLETED
meetings. Choose a student from the selected meeting's roster, select Present, Late,
Absent, Left early or Excused, and provide a 3–1000 character reason. Saving refreshes
the roster and summary. Entry/exit times and existing suspected-cheating flags are
preserved. Scheduled/cancelled meetings are disabled; archived semesters reject writes.
Each change records the staff identity, role and reason in attendance_decisions. The
backend enforces course ownership. Use the movement buttons for physical entry/exit.


Professor workspace: assets/professor.js supplies Today, course details, integrated
objections, report exports, check-in timing and ten-second live refresh. The new
professor.css and professor-design.js retain the blue palette and responsive record
cards from the admin panel. Backend ownership checks restrict all professor views.
The browser check now exercises quick-start from Today, draft-safe live updates,
manual attendance, objections through student submission and professor approval,
course/student navigation, CSV downloads, PDF generation, and mobile layouts.

Student workspace: /student serves student.html with assets/student.js, student.css and
student-design.js. It shares branding, status colors and mobile record cards with the
other panels. Public HTML contains no attendance data; authenticated /api/me endpoints
supply only the signed-in student's information. The shared password-change component
handles required resets. Objections are integrated into the student page and use the
existing correction-request API. See backend/check_student_frontend.py for verification.
