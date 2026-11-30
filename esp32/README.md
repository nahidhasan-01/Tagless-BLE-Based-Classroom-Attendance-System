# ESP32 attendance connectivity prototype

This directory contains the ESP32 BLE scanner for testing the existing `/api/detections` endpoint.

## Arduino setup

1. Install the ESP32 board package in Arduino IDE.
2. Open `AttendanceESP32/AttendanceESP32.ino`.
3. Copy `AttendanceESP32/secrets.example.h` to `AttendanceESP32/secrets.h`.
4. Set the 2.4 GHz Wi-Fi credentials and PC backend URL in `secrets.h`.
5. Set `BEACON_ID` to the active beacon's database ID.
6. Select an ESP32 board and upload the sketch.
7. Do not install `NimBLE-Arduino`; this sketch uses the ESP32 board package's built-in BLE library.

Keep `secrets.h` uncommitted. The repository ignores `esp32/**/secrets.h`.

## Testing

### UniCheck Android automatic check-in

1. Give the active scanner a device key. Set `TAGLESS_DEVICE_KEY_1` in
   the backend environment for beacon 1 and set the same value as
   `DEVICE_KEY` in the scanner's private `secrets.h`. Use the scanner's
   actual numeric beacon ID in both configurations.
2. Restart the updated backend with `HOST=0.0.0.0` and upload the scanner
   sketch. Use the PC's Wi-Fi IPv4 address in `SERVER_URL`.
3. Build and install **UniCheck**, sign in with an enrolled test
   student, and tap **Enable / retry** under **Bluetooth attendance**.
   Allow Nearby devices if prompted and leave the app open.
4. Start an attendance session in the scanner's assigned classroom. Bring
   the phone near the scanner through two scan cycles, then confirm the
   professor dashboard shows one attendance record.
5. Walk away with the phone. After three weak or missed scans, look for
   `EXIT POST` in Serial Monitor and a temporary exit in the dashboard.
   Return to test re-entry. Leave again and close the session to verify
   that the last departure appears as the final exit.

The app obtains a stable, opaque UUID from the authenticated backend and
broadcasts it as a 128-bit BLE service UUID. No student name or university
ID is advertised. A static UUID can be copied, and RSSI indicates proximity
only. This first version pauses advertising when the app leaves the foreground.

### Legacy named advertiser test

1. Copy `.env.example` to `backend/.env` and set `HOST=0.0.0.0` and `PORT=3000`.
2. Start the backend and confirm `http://<pc-ip>:3000/api/health` works on the phone.
3. Create a classroom and active beacon in the admin panel.
4. Enroll a test student and start exactly one active session for that classroom.
5. Advertise `CLASSROOM-STUDENT` from nRF Connect.
6. Hold the phone near the board and read the MAC address from the Serial Monitor at 115200 baud.
7. Register that MAC as the test student's `device_hash`.
8. Reset or wait for the cooldown, then test again.

A successful request returns HTTP 201. HTTP 404 and 409 responses usually indicate missing beacon, tag, enrollment or active-session setup.

## Limitations

- The legacy named advertiser test depends on a BLE MAC address.
- iPhones and other devices may rotate advertised addresses.
- The scanner starts with an entry threshold of -63 dBm and an exit
  threshold of -68 dBm. Calibrate both at the final mounting position.
  A lost advertisement can also mean the app stopped broadcasting.
- Mobile token detections require the scanner key. Legacy MAC detections
  also require it when a key is configured for their beacon.
- The setup is intended only for a trusted local-network classroom demonstration.
