from pathlib import Path
import sqlite3
from xml.sax.saxutils import escape
from zipfile import ZipFile, ZIP_DEFLATED
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parent
OUT = ROOT / 'Database_and_Project_Progress_Report.docx'
parts = []

def p(text, style=None):
    props = f'<w:pPr><w:pStyle w:val="{style}"/></w:pPr>' if style else ''
    parts.append(f'<w:p>{props}<w:r><w:t xml:space="preserve">{escape(text)}</w:t></w:r></w:p>')

def table(headers, rows):
    xml = '<w:tbl><w:tblPr><w:tblW w:w="0" w:type="auto"/><w:tblBorders>'
    for edge in ('top','left','bottom','right','insideH','insideV'):
        xml += f'<w:{edge} w:val="single" w:sz="4" w:color="D6DFE8"/>'
    xml += '</w:tblBorders></w:tblPr>'
    for i, row in enumerate([headers] + rows):
        xml += '<w:tr>'
        if i == 0:
            xml += '<w:trPr><w:tblHeader/></w:trPr>'
        for cell in row:
            shade = '<w:shd w:fill="E9EFF6"/>' if i == 0 else ''
            bold = '<w:rPr><w:b/></w:rPr>' if i == 0 else ''
            xml += f'<w:tc><w:tcPr>{shade}</w:tcPr><w:p><w:r>{bold}<w:t>{escape(str(cell))}</w:t></w:r></w:p></w:tc>'
        xml += '</w:tr>'
    parts.append(xml + '</w:tbl>')

p('Classroom Attendance System', 'Title')
p('Database and Project Progress Report', 'Subtitle')
p('Status as of 13 October 2026 | Prepared from the current local workspace')
p('1. Project overview', 'Heading1')
p('We have built a local classroom attendance prototype around a shared SQLite database. The system includes a Python FastAPI backend, a professor web dashboard, and a native Android student app. Professors can manage enrollments and class meetings, inspect attendance, record manual classroom movements, and view student history. Students can sign in and read their own courses and attendance. Automatic BLE attendance collection remains a future stage.')
p('This report describes the implementation and database state visible in the project files. It is a progress snapshot rather than a complete conversation log. Database records and existing build artifacts do not prove that the system has been tested in a real classroom.')

p('2. Database implemented so far', 'Heading1')
p('The main database is Attendance_Updated.db. The backend opens connections in read-only mode by default and uses explicit write transactions with commit/rollback. Foreign-key enforcement is enabled on backend connections. Primary keys identify records, foreign keys connect related tables, UNIQUE constraints prevent duplicates, and CHECK constraints restrict stored statuses.')
c = sqlite3.connect((ROOT / 'Attendance_Updated.db').as_uri() + '?mode=ro', uri=True)
purposes = {
 'users':'Student, professor and admin account structure; identity, role, activity and password hash.',
 'courses':'Course details and the professor responsible for each course.',
 'classrooms':'Physical room information; includes an optional Wi-Fi identifier.',
 'enrollments':'Student-to-course membership, with ACTIVE or DROPPED status.',
 'class_sessions':'Individual meetings, schedules, lifecycle status and attendance timing rules.',
 'attendance':'One saved attendance result per student/session, with entry and exit times.',
 'auth_sessions':'Hashed login tokens with account links and expiry times.',
 'attendance_movements':'Ordered manual first-entry, temporary-exit, re-entry and final-exit events.',
 'beacons':'Classroom beacon configuration; hardware integration is pending.',
 'detection_logs':'Storage for signal detections and validation results; automated ingestion is pending.',
 'attendance_overrides':'Structure for attendance corrections and reasons; correction workflow is pending.',
 'legacy_students':'Preserved older student records.',
 'legacy_sessions':'Preserved older class-session records.',
 'legacy_attendance_events':'Preserved older attendance-event records.',
}
rows=[]
for name, purpose in purposes.items():
    rows.append((name, c.execute(f'SELECT COUNT(*) FROM "{name}"').fetchone()[0], purpose))
table(['Table', 'Rows', 'Purpose / status'], rows)
p('SQLite also maintains sqlite_sequence internally. The application database has 14 user tables and two reporting views: professor_attendance_view and session_summary_view. These views summarize saved attendance rows; the API additionally calculates missing attendance from the current roster.')

p('3. Current data snapshot', 'Heading1')
p('There are 46 user accounts: 45 students and one professor. No admin account is currently present, although admin permissions exist in the code. The database contains one course, one classroom, one beacon configuration, and one completed class session. All 45 enrollment rows are ACTIVE.')
p('Only two attendance results are stored: one PRESENT and one ABSENT. The movement-history table and attendance-correction table are empty. One detection-log row already exists, but this is not evidence of a working automated BLE pipeline. One authentication-session row is stored; its presence does not establish that the login remains valid.')
p('Saved attendance and inferred attendance are different. For the completed meeting, the remaining 43 enrolled students have no saved attendance rows. Under the current reporting rules, those missing results are inferred as ABSENT, giving 1 present and 44 absent in the API report. The inferred results are calculated when requested and are not inserted into the database.')
p('Some README examples describe an earlier two-student enrollment state. The current database has 45 active enrollments, and this report uses that verified snapshot.')

p('4. How the database relationships work', 'Heading1')
p('A professor account owns courses. Students join courses through enrollments. Each course has class sessions, and each session takes place in a classroom. Attendance connects a student to a session, with a unique student/session pair. Movement events link to the student, session and staff member who recorded them.')
p('Beacons belong to classrooms. Detection logs connect a student, a session and a beacon; attendance can reference first and last detections. Attendance overrides link a saved attendance result to the person making a correction. Authentication sessions link login-token hashes to user accounts.')

p('5. Backend and security completed', 'Heading1')
p('The current backend uses Python and FastAPI and serves both the APIs and the dashboard. An earlier JavaScript backend is preserved in archive/javascript-backend.zip. API documentation and a Postman collection are included for development and testing.')
p('Authentication includes login, own-profile lookup, logout, password change, and a trusted local password setup/reset tool. Passwords use salted Argon2 hashes. Login tokens are random, with only SHA-256 digests stored in the database. Sessions expire after 30 minutes; password changes and resets revoke the account’s sessions. Password-verification requests have a per-process rate limit.')
p('Access controls separate students, professors and admins. Students see their own allowed data; professors manage their own courses; admins have wider access. The backend checks account activity and role for authenticated requests. Missing authentication, forbidden roles and inaccessible resources are handled by the API.')
p('The prototype runs locally on port 3000 and binds to loopback. A shared deployment still needs HTTPS and deployment hardening. This report contains no passwords, tokens, personal contact details or device identifiers.')

p('6. Attendance and classroom workflows completed', 'Heading1')
p('Enrollment controls can add an existing student, drop an enrollment, or reinstate it. Repeated enrollment requests avoid duplicates. Dropping a student preserves saved attendance.')
p('Session management can create a meeting, start SCHEDULED meetings, close ACTIVE meetings, and cancel eligible SCHEDULED meetings. Completed and cancelled meetings cannot be reopened through these endpoints. The server checks valid time ranges, timing settings, ownership and booking conflicts for courses, classrooms and professors. Times use Asia/Seoul local time. Starting and closing are manual.')
p('Attendance reports provide rosters, saved statuses, entry/exit times and session summaries. Missing records are PENDING before completion, inferred ABSENT after completion, and NOT_APPLICABLE for cancelled sessions. Staff can inspect a student’s attendance history, restricted to the professor’s own courses. History includes recorded/inferred labels and movement timelines; completed-session summaries exclude planned and cancelled meetings.')
p('Manual movement recording supports first entry, temporary exit and re-entry during an active meeting. First entry stays fixed across re-entries, and present/late classification is separate from movement state. Unique request IDs prevent duplicate movement submissions. Closing a meeting converts the final unreversed temporary exit into FINAL_EXIT and stores that departure time. If no departure was recorded, the system does not invent an exit time. Historical completed meetings are not backfilled.')

p('7. Interfaces and supporting work completed', 'Heading1')
p('The professor dashboard includes sign-in, course selection, attendance search, enrollment management, session scheduling and lifecycle actions, movement history, and a student attendance-history dialog. It uses local HTML, CSS and JavaScript assets and reads data through the backend APIs.')
p('The Android student prototype is written in Kotlin and supports Android 8.0 or later. It includes student login, course and session lists, personal attendance, entry/exit display, refresh and logout. A debug APK is present at student-android/app/build/outputs/apk/debug/app-debug.apk. The app does not scan BLE beacons or submit automatic attendance. Its detailed movement timeline is not yet exposed in the Android UI.')
p('Windows helper scripts support starting/checking the backend, setting passwords, building/installing the Android app and connecting a phone over USB. Database backups exist for earlier authentication, enrollment, student-name and movement-history changes. Archived source packages preserve earlier backend and frontend stages. These files document recovery points; their existence does not prove a restore has been tested.')

p('8. Verification and evidence', 'Heading1')
p('Read-only checks performed for this report returned SQLite integrity_check = ok and no foreign-key violations. Counts above were queried directly from Attendance_Updated.db without changing its records.')
p('The repository includes automated tests for the API, permissions, sessions, movements, frontend assets and student history. The backend test result from this report preparation is recorded below. Existing Android JVM test results show four tests with zero failures and zero errors from the saved 23 September 2026 run; Android tests and a phone installation were not rerun for this report. Browser screenshots and Android lint/build artifacts are also present.')
p('Backend verification on 13 October 2026: 81 tests passed in 26.25 seconds. Three warnings were reported: two dependency deprecation warnings and a permission warning preventing pytest from updating its cache. No tests failed.')

p('9. Work still remaining', 'Heading1')
for text in [
 'Verify the Android APK on a physical phone and confirm the classroom beacon configuration against the real hardware.',
 'Implement Android BLE scanning, permissions and background behavior, plus authenticated detection submission to the backend.',
 'Implement signal validation, filtering and automatic entry/exit processing, then test boundaries, missed detections and re-entry in a real classroom.',
 'Implement attendance finalization, early-departure rules and professor corrections using the existing override/audit structure.',
 'Preserve historical enrollment intervals or session roster snapshots. Current inferred historical attendance can change when enrollment changes and should not be treated as finalized official records.',
 'Prepare secure shared hosting and operational backup/restore procedures before broader use.'
]:
    p('• ' + text)

p('10. Reference files', 'Heading1')
p('Database: Attendance_Updated.db. Backend: backend/app.py, db.py, auth.py, permissions.py, sessions.py and movements.py. Documentation: backend/README.md, frontend/README.md and student-android/README.md. Tests: backend/tests and the Android test-results directory. Recovery material: backups/ and archive/.')

c.close()

ns = 'http://schemas.openxmlformats.org/wordprocessingml/2006/main'
document = f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:document xmlns:w="{ns}"><w:body>' + ''.join(parts) + '<w:sectPr><w:pgSz w:w="11906" w:h="16838"/><w:pgMar w:top="1000" w:right="1000" w:bottom="1000" w:left="1000"/></w:sectPr></w:body></w:document>'
styles = f'''<w:styles xmlns:w="{ns}"><w:docDefaults><w:rPrDefault><w:rPr><w:rFonts w:ascii="Calibri" w:hAnsi="Calibri"/><w:sz w:val="22"/></w:rPr></w:rPrDefault><w:pPrDefault><w:pPr><w:spacing w:after="140" w:line="276" w:lineRule="auto"/></w:pPr></w:pPrDefault></w:docDefaults><w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/></w:style><w:style w:type="paragraph" w:styleId="Title"><w:name w:val="Title"/><w:rPr><w:b/><w:color w:val="17365D"/><w:sz w:val="42"/></w:rPr></w:style><w:style w:type="paragraph" w:styleId="Subtitle"><w:name w:val="Subtitle"/><w:rPr><w:color w:val="526579"/><w:sz w:val="28"/></w:rPr></w:style><w:style w:type="paragraph" w:styleId="Heading1"><w:name w:val="heading 1"/><w:pPr><w:keepNext/><w:spacing w:before="260" w:after="120"/><w:outlineLvl w:val="0"/></w:pPr><w:rPr><w:b/><w:color w:val="17365D"/><w:sz w:val="28"/></w:rPr></w:style></w:styles>'''
content_types = '<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/><Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/></Types>'
rels = '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>'
doc_rels = '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/></Relationships>'
with ZipFile(OUT, 'w', ZIP_DEFLATED) as z:
    for name, body in {'[Content_Types].xml':content_types,'_rels/.rels':rels,'word/document.xml':document,'word/styles.xml':styles,'word/_rels/document.xml.rels':doc_rels}.items():
        ET.fromstring(body)
        z.writestr(name, body)
with ZipFile(OUT) as z:
    assert z.testzip() is None
print(OUT)
print(f'Validated Word document: {OUT.stat().st_size:,} bytes')
