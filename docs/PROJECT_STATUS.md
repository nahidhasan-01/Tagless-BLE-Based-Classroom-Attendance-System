# Project status - 12 November 2026

## Implemented

- Admin, professor and student web panels with role-scoped backend permissions.
- Course, classroom, beacon and account management; professor assignments and student enrollment.
- Required password changes after resets/imports, session revocation and Argon2 password hashing.
- Academic-term archive/restore, CSV account import and bulk enrollment.
- Manual session lifecycle, attendance decisions with reasons and movement timelines.
- BLE detection ingestion with active-session and check-in-window checks, late classification and manual-record precedence.
- ESP32 connectivity-test firmware with BLE name filtering, RSSI confirmation and POST cooldown.
- Stable completed-meeting roster snapshots when closing meetings or changing enrollment.
- Student objections with professor/admin review, responses and decision history.
- Live professor/student refresh, course-specific history and CSV/print-to-PDF reporting.
- Native Kotlin student prototype for login, courses and personal attendance.
- Reproducible fictional demo data, Windows helpers, schema-only export and CI.

## Not yet complete

- ESP32 firmware and real hardware provisioning.
- Android BLE scanning and background operation.
- Signal filtering/proximity validation and reliable automatic entry/exit movements.
- Real-classroom evaluation of radio reliability, disconnects and re-entry.
- Authenticated device ingestion and production HTTPS/deployment hardening.
- Automatic meeting start/close; these remain professor-controlled.

## Data and credentials

The publication contains code and a database schema, not the live database. Passwords,
student data exports, session records, device identifiers, private configuration, signing
keys and backups stay local. All public setup/browser-test identities are fictional.
Set your own passwords after generating the demo database. No shared default password
is provided. The local application and its existing records are separate from this
publication checkout and have not been replaced by demo data.

The October progress report is preserved under docs/history as a historical snapshot.
Its counts and unfinished-work statements describe that date, not the current code.

## Verification

See the repository README for commands. Backend tests run against temporary databases;
Windows Edge/Playwright checks use temporary copies of the fictional demo database.
Generated screenshots, PDFs and APKs are not committed. A source archive is not a
substitute for successful verification of the uploaded Git commit.
