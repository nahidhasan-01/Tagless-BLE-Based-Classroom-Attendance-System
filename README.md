# Tagless BLE-Based Classroom Attendance System

A local classroom attendance prototype with a **FastAPI/SQLite backend**, three web panels, and a native Kotlin Android student app.

## Current implementation

- **Admin:** accounts, professor assignments, courses, classrooms, beacon registration, enrollment, semesters, account security, audit history, bulk CSV import, and reports.
- **Professor:** today's meetings, course/student details, manual attendance, classroom movements, live attendance refresh, objection reviews, and CSV/print-to-PDF reports.
- **Student:** enrolled courses and professors, personal attendance and movement history, attendance summaries, objections and professor responses, personal CSV/PDF reports, and password changes.
- **Attendance:** ESP32 detection API, active-session checks, enforced attendance windows, late classification, manual-record precedence, and historical roster preservation.
- **ESP32 prototype:** a connectivity-test firmware with BLE name filtering, RSSI confirmation, cooldown handling and Wi-Fi failure reporting is available in `esp32/`. Real-classroom hardware verification remains unfinished.
- **Android:** student login, courses, class sessions and personal attendance. Phone BLE scanning and ESP32 production provisioning are **not included**; signal filtering and real-classroom hardware verification remain unfinished.

No live database, passwords, session tokens, private `.env`, student exports, signing keys, backups or generated builds are published. A fictional demo database is generated locally.

## Quick start on Windows

Python **3.14** is the tested version. From a fresh clone:

```powershell
python -m venv backend/.venv
& .\backend\.venv\Scripts\python.exe -m pip install -r backend/requirements.txt
& .\backend\.venv\Scripts\python.exe backend/init_demo.py
Copy-Item backend/.env.example backend/.env
& .\backend\.venv\Scripts\python.exe backend/create_admin.py
& .\backend\.venv\Scripts\python.exe backend/set_password.py --id P002
& .\backend\.venv\Scripts\python.exe backend/set_password.py --id S1003
& ".\Start Backend.cmd"
```

Set your own passwords when prompted; there are **no default credentials**. The demo initializer refuses to overwrite an existing database. `create_admin.py` creates a separate first administrator; it does not promote a student or professor.

| Panel | Local URL | Account |
| --- | --- | --- |
| Admin | http://127.0.0.1:3000/admin | ID chosen during first-admin setup |
| Professor | http://127.0.0.1:3000/ | P001-P005 after setting a password |
| Student | http://127.0.0.1:3000/student | S1001-S1045 after setting a password |
| API docs | http://127.0.0.1:3000/docs | Public documentation; data endpoints require login |
| Health | http://127.0.0.1:3000/api/health | Public status |

Keep the backend process running while using the panels. Closing it or restarting Windows stops this local server; it is not installed as a Windows service. A page reload requires signing in again because tokens stay in page memory. Admin password resets/imports require a new password on first sign-in.

On Linux/macOS, use `backend/.venv/bin/python`, run `backend/main.py` directly, and use the same initialization scripts. Manual movement timestamps currently follow the server timezone, so configure the host for Asia/Seoul; automatic attendance-window calculations explicitly use UTC+9.

## Demo data

`backend/init_demo.py` creates 45 fictional students, five fictional professors, eight courses, seven classrooms, one beacon and one completed meeting. All students are enrolled in all demo courses. It creates no passwords, admin accounts or active login sessions. Use `--path <new-file>` to initialize a different location; set `DATABASE_PATH` to that file when running the backend or browser checks.

| Professor | Demo assignments |
| --- | --- |
| P001 | Embedded Systems Lab, Operating Systems, Introduction to AI |
| P002 | Java Programming, Software Engineering |
| P003 | Database Systems |
| P004 | Data Structures |
| P005 | Computer Networks |

## Attendance rules

1. The professor manually starts the meeting.
2. BLE packets must identify an active registered beacon and enrolled student.
3. The server must be inside the stored attendance window. New defaults for a 10:00 meeting are **09:50-10:20** in Asia/Seoul.
4. Initial arrivals strictly after the late threshold (default 10:10) are LATE. Exact window boundary instants are included.
5. Outside-window packets are logged as rejected when their IDs are resolved; they do not change attendance. Manual decisions and movement/final-exit records take precedence.
6. The professor manually closes the meeting. The system does not invent missing entry/exit times. Missing attendance is inferred and labeled.

Saved rosters keep completed-meeting reports stable across later enrollment changes. Legacy rosters captured after the fact are a baseline, not proof of original historical membership. Students can object to completed-meeting attendance; their assigned professor or an admin approves/rejects the request with a recorded reason. Archived semesters are read-only until restored.

The detection endpoint currently trusts the local network and does not authenticate devices. Production deployment still requires device authentication, HTTPS, appropriate shared rate limits and deployment hardening.

## Tests and verification

```powershell
& .\backend\.venv\Scripts\python.exe -m pytest backend/tests -q
& .\backend\.venv\Scripts\python.exe backend/check_db.py
```

Browser checks require Windows, Microsoft Edge and Playwright:

```powershell
& .\backend\.venv\Scripts\python.exe -m pip install -r backend/requirements-ui.txt
& .\backend\.venv\Scripts\python.exe backend/check_frontend.py
& .\backend\.venv\Scripts\python.exe backend/check_admin_frontend.py
& .\backend\.venv\Scripts\python.exe backend/check_student_frontend.py
```

Initialize the fictional demo database before browser checks. Browser tests use temporary database copies, set temporary passwords and save screenshots/PDFs under the ignored `backend/test-artifacts/` directory. They never modify the source demo database. GitHub Actions runs backend tests plus demo initialization and database integrity checks.

## Android

See [student-android/README.md](student-android/README.md). The project uses Android Gradle Plugin 8.13.2, Kotlin 2.2.21, Gradle 8.13, JDK 21, compile/target API 36 and Android 8.0+ (API 26). The retained Gradle wrapper pins and verifies the distribution. Use Android Studio or the documented local setup helper. Generated APKs, SDKs, Gradle caches and machine-specific `local.properties` stay out of Git.

The Android prototype does not implement the new web objection/password-reset interfaces. Students can use the student web panel to complete required password changes and submit objections. Do not treat an existing APK as evidence of real-device BLE validation.

## Source layout

| Path | Purpose |
| --- | --- |
| `backend/` | API, permissions, authentication, attendance, migrations and tests |
| `frontend/` | Admin, professor and student panels |
| `student-android/` | Android student prototype and Gradle wrapper |
| `esp32/` | ESP32 BLE-to-backend connectivity-test firmware |
| `database/schema.sql` | Current database structure, with no records |
| `backend/init_demo.py` | Fictional, reproducible demo initializer |
| `docs/` | Current project status and historical progress report |
| `.github/workflows/` | Backend continuous integration |
| Root `*.cmd` files | Windows launch/build/setup helpers |

The October 2026 progress report and its generator are historical artifacts; use [docs/PROJECT_STATUS.md](docs/PROJECT_STATUS.md) for the current state. Downloaded tools, old source ZIPs, private backups and runtime database files remain local. No software license has been selected; no additional reuse license is granted.
