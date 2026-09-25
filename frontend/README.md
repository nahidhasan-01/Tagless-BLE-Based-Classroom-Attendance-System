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
Optional attendance settings are stored for the future BLE-processing stage.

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

The Android student app is in ../student-android. BLE scanning and automatic attendance remain future stages. Click student names to open attendance history; active sessions support professor-recorded entry, temporary exit and re-entry.

