# UniCheck — Android student app

Native Kotlin app for Android 8.0 or later. Connects to the existing Python FastAPI backend.
Includes student sign-in, enrolled courses, sessions, personal attendance, and foreground Bluetooth attendance. The phone advertises an opaque token and the classroom ESP32 submits the detection.

## Test on your Android phone

1. Start the Python server using **Start Backend.cmd**. Keep its window open.
2. On the phone, enable Developer options (usually Settings > About phone > tap Build number seven times), then USB debugging.
3. Connect the phone by USB, unlock it and approve the computer's debugging prompt.
4. Run **Install Student App.cmd** from the project folder. It installs the debug APK and forwards the backend port over USB.
5. Open **UniCheck**. Keep the server address `http://127.0.0.1:3000`.
6. Sign in with student ID **S1003** and the password you previously set. Another demo student ID is **S1004**. No default password is embedded in the app. Use **Set Password.cmd** if needed.
7. Check Courses and Attendance. An empty course list means the professor must enroll this student through the professor dashboard's Students page.
8. After reconnecting the USB cable, run **Connect Android Phone.cmd** again.

The default USB test uses the backend's loopback address. For automatic attendance, follow the [ESP32 setup](../esp32/README.md#unicheck-android-automatic-check-in) so the scanner can reach the backend over Wi-Fi. In the app, tap **Enable / retry**, allow Nearby devices, and keep UniCheck open during the check-in.

## Build and checks

Run **Build Android App.cmd**. It runs JVM tests, Android lint and a debug APK build.
APK: `app/build/outputs/apk/debug/app-debug.apk`.
Tools are stored in `../.android-tools`: Microsoft JDK 21, Gradle 8.13, Android SDK.
Versions: Android Gradle plugin 8.13.2, Kotlin 2.2.21, compile/target API 36, minimum API 26.
`setup_tools.py` downloads and verifies tool archives; network access is required. SDK installation requires acceptance of Google's Android SDK terms.
On another computer set `local.properties` to that machine's SDK directory before building.
No emulator or Android Studio is required to install the APK on a physical phone.

## Connection and account behavior

- Uses the existing login, profile, courses, sessions and personal-attendance APIs.
- Student accounts only; professor accounts use the web dashboard.
- Tokens and student data are held in process memory. Closing the process requires login again. The server expires tokens after 30 minutes.
- The server address and Bluetooth attendance preference are saved on the phone. Passwords and tokens are held in memory.
- Debug builds permit HTTP only for localhost and emulator loopback. Remote servers require HTTPS. Release builds permit HTTPS only.
- Entry and exit show "Not recorded" when the backend has no timestamp; inferred attendance is labeled explicitly.
- Sign-out attempts server token revocation and always clears the phone's session.
- Unit tests use an isolated mock HTTP server; they do not change your database.

## Remaining project stages

1. Verify this APK on the physical Android phone.
2. Register the classroom beacon, implement Android BLE scanning and permissions.
3. Add authenticated detection submission and server-side attendance rules.
4. Test real entry/exit behavior, missed signals, background execution and classroom boundaries.

The current APK does not detect a beacon or automatically mark attendance.
