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

- Identity currently depends on a BLE MAC address.
- iPhones and other devices may rotate advertised addresses.
- RSSI threshold `-63` is only a starting value and must be calibrated at the final mounting position.
- The detection endpoint has no ESP32 authentication.
- The setup is intended only for a trusted local-network classroom demonstration.
