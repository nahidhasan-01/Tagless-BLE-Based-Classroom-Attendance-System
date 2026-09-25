# Tagless BLE-Based Classroom Attendance System

A classroom attendance prototype with a Python FastAPI backend, professor web dashboard, and native Kotlin Android student app. Students use their phones rather than separate attendance tags.

**Current status:** login, enrollment, session management, manual attendance movements, and student history work. **ESP32 firmware, Android BLE scanning, and automatic attendance submission are planned, not implemented.**

## Features

- Argon2 password hashing, expiring bearer sessions, logout and password reset.
- Professor permissions scoped to their own courses; students see their own attendance.
- Course enrollment and scheduled, active, completed or cancelled class sessions.
- First entry, temporary exit, re-entry, and final exit history.
- Clickable student names with attendance history across the professor's courses.
- Android student login, courses, sessions, and personal attendance.
- Fictional 45-student demo database generated locally; no real student database is published.

Closing a session finalizes the last unreversed temporary exit at its recorded departure time. It does not invent missing exit times. Missing attendance is inferred from the current roster and labeled accordingly; historical enrollment snapshots are not implemented.

## Architecture

```mermaid
flowchart LR
    ESP[ESP32 BLE beacon - planned] -. advertisements .-> Android[Android student app]
    Android --> API[Python FastAPI API]
    Web[Professor web dashboard] --> API
    API --> DB[(SQLite)]
```

BLE signals are not yet used by the app or backend. Current movement recording is manual and professor-controlled.

## Run locally on Windows

Use Python 3.14 (the tested version). From the repository folder in PowerShell:

```powershell
python -m venv backend/.venv
& .\backend\.venv\Scripts\python.exe -m pip install -r backend/requirements.txt
& .\backend\.venv\Scripts\python.exe backend/init_demo.py
Copy-Item backend/.env.example backend/.env
& .\backend\.venv\Scripts\python.exe backend/set_password.py --id P001
& ".\Start Backend.cmd"
```

The initializer refuses to overwrite an existing database. Choose a password of 12-128 characters; input is hidden. There is no default password.

- Professor dashboard: <http://127.0.0.1:3000/>
- API documentation: <http://127.0.0.1:3000/docs>
- Health check: <http://127.0.0.1:3000/api/health>
- Professor demo ID: `P001`
- Student demo IDs: `S1001` through `S1045`

Set a student's password with `backend/set_password.py --id S1003` using the virtual-environment Python before Android login. The website is for professors; students use the Android app.

On macOS/Linux, use `backend/.venv/bin/python` and run `backend/main.py` directly instead of the Windows launchers. Schedule and manual movement times currently depend on the server's local timezone; the dashboard schedule guidance assumes Asia/Seoul. Use that timezone for this prototype.

## Android app

Open `student-android` in Android Studio, install Android SDK platform 36 and build tools 35.0.0, and use Gradle 8.13 with JDK 21. The project uses Android Gradle Plugin 8.13.2 and Kotlin 2.2.21. Minimum phone version: Android 8.0 (API 26).

Alternatively, `student-android/setup_tools.py` downloads checksum-verified Windows JDK, Gradle and Android command-line tools into `.android-tools`. Install the SDK packages and accept their licenses, then create `student-android/local.properties` with your SDK path. Example (escape the Windows drive colon):

```properties
sdk.dir=C\:/path/to/project/.android-tools/sdk
```

Run `Build Android App.cmd` with project-local tools, or run `./gradlew testDebugUnitTest lintDebug assembleDebug` inside `student-android` with your configured JDK/SDK. The wrapper pins Gradle 8.13 and verifies its distribution checksum. The build creates `student-android/app/build/outputs/apk/debug/app-debug.apk`.

For a USB-connected Android phone:

1. Enable USB debugging and authorize your computer.
2. Keep the Python backend running.
3. Run `Install Student App.cmd` (requires the project-local Android platform tools).
4. Open **Classroom Student** and use server address `http://127.0.0.1:3000`.
5. Sign in with a demo student ID and the password you set.

`Connect Android Phone.cmd` re-establishes port forwarding after reconnecting the cable. With an external SDK, use `adb reverse tcp:3000 tcp:3000` and `adb install -r <APK path>` instead.

Remote servers require HTTPS. The backend currently binds to loopback; this repository is a local prototype, not a production deployment configuration. Tokens remain in app/browser memory, and process exit or page reload requires login again.

## Tests

```powershell
& .\backend\.venv\Scripts\python.exe -m pytest backend/tests -q
& .\backend\.venv\Scripts\python.exe backend/check_db.py
```

Optional Windows browser checks require Microsoft Edge and `backend/requirements-ui.txt`. Run `backend/check_frontend.py` after creating the demo database. Tests use a temporary database copy. GitHub Actions runs backend tests on Python 3.14.

## Project layout

| Folder | Purpose |
| --- | --- |
| `backend/` | API, authentication, attendance rules and tests |
| `frontend/` | HTML/CSS/JavaScript professor dashboard |
| `student-android/` | Kotlin Android student application |
| `database/schema.sql` | Database structure only |
| `backend/init_demo.py` | Fictional demo data generator |

The live database, backups, account credentials, tokens, `.env`, signing keys, downloaded tools, screenshots and build outputs are excluded from source control. Published sample identifiers and names are fictional.

## Next stages

1. ESP32 classroom beacon firmware and registration.
2. Android BLE scanning and authenticated detection submission.
3. Signal filtering, uncertain-connection state and reliable movement detection.
4. Real-device tests for temporary exits, re-entry, early departure and disconnection.
5. Time-inside calculations, correction audit UI and report export.

No software license has been selected yet; no additional reuse permissions are granted by this repository.
