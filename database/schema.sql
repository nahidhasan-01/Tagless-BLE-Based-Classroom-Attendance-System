-- Database schema only. No account, credential or attendance records.
PRAGMA foreign_keys=ON;

CREATE TABLE academic_terms(term_id INTEGER PRIMARY KEY, name TEXT NOT NULL,
            academic_year INTEGER NOT NULL, archived INTEGER NOT NULL DEFAULT 0, UNIQUE(name,academic_year));

CREATE TABLE account_security(user_id INTEGER PRIMARY KEY REFERENCES users(user_id),
            must_change_password INTEGER NOT NULL DEFAULT 0);

CREATE TABLE admin_audit (
            audit_id INTEGER PRIMARY KEY, actor_id INTEGER NOT NULL REFERENCES users(user_id),
            action TEXT NOT NULL, resource TEXT NOT NULL, resource_id INTEGER NOT NULL,
            changes TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);

CREATE TABLE attendance (
  attendance_id INTEGER PRIMARY KEY AUTOINCREMENT,
  student_id INTEGER NOT NULL,
  session_id INTEGER NOT NULL,
  status TEXT NOT NULL DEFAULT 'ABSENT' CHECK(status IN ('PRESENT','LATE','ABSENT','LEFT_EARLY','EXCUSED')),
  entry_time TEXT,
  exit_time TEXT,
  verification_method TEXT DEFAULT 'BLE' CHECK(verification_method IN ('BLE','BLE_WIFI','MANUAL')),
  first_detection_id INTEGER,
  last_detection_id INTEGER,
  created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  UNIQUE(student_id, session_id),
  FOREIGN KEY(student_id) REFERENCES users(user_id),
  FOREIGN KEY(session_id) REFERENCES class_sessions(session_id),
  FOREIGN KEY(first_detection_id) REFERENCES detection_logs(detection_id),
  FOREIGN KEY(last_detection_id) REFERENCES detection_logs(detection_id)
);

CREATE TABLE attendance_decisions(
          decision_id INTEGER PRIMARY KEY, student_id INTEGER NOT NULL REFERENCES users(user_id),
          session_id INTEGER NOT NULL REFERENCES class_sessions(session_id),
          actor_id INTEGER NOT NULL REFERENCES users(user_id), actor_role TEXT NOT NULL,
          status TEXT NOT NULL, suspected_cheating INTEGER NOT NULL CHECK(suspected_cheating IN (0,1)),
          reason TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);

CREATE TABLE attendance_movements (
            movement_id INTEGER PRIMARY KEY,
            session_id INTEGER NOT NULL REFERENCES class_sessions(session_id),
            student_id INTEGER NOT NULL REFERENCES users(user_id),
            event_type TEXT NOT NULL CHECK(event_type IN ('FIRST_ENTRY','TEMPORARY_EXIT','RE_ENTRY','FINAL_EXIT')),
            occurred_at TEXT NOT NULL,
            recorded_by INTEGER REFERENCES users(user_id),
            request_id TEXT NOT NULL UNIQUE,
            source TEXT NOT NULL DEFAULT 'MANUAL',
            CHECK((source='MANUAL' AND recorded_by IS NOT NULL)
               OR (source='BLE' AND recorded_by IS NULL))
        );

CREATE TABLE attendance_overrides (
  override_id INTEGER PRIMARY KEY AUTOINCREMENT,
  attendance_id INTEGER NOT NULL,
  changed_by INTEGER NOT NULL,
  old_status TEXT,
  new_status TEXT NOT NULL CHECK(new_status IN ('PRESENT','LATE','ABSENT','LEFT_EARLY','EXCUSED')),
  reason TEXT NOT NULL,
  changed_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  FOREIGN KEY(attendance_id) REFERENCES attendance(attendance_id),
  FOREIGN KEY(changed_by) REFERENCES users(user_id)
);

CREATE TABLE auth_sessions (
                token_hash TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
                created_at INTEGER NOT NULL,
                expires_at INTEGER NOT NULL CHECK(expires_at > created_at)
            );

CREATE TABLE beacons (
  beacon_id INTEGER PRIMARY KEY AUTOINCREMENT,
  classroom_id INTEGER NOT NULL,
  beacon_uuid TEXT NOT NULL UNIQUE,
  major_id INTEGER,
  minor_id INTEGER,
  tx_power INTEGER,
  label TEXT,
  status TEXT NOT NULL DEFAULT 'ACTIVE' CHECK(status IN ('ACTIVE','INACTIVE','MAINTENANCE')),
  created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  FOREIGN KEY(classroom_id) REFERENCES classrooms(classroom_id)
);

CREATE TABLE class_sessions (
  session_id INTEGER PRIMARY KEY AUTOINCREMENT,
  course_id INTEGER NOT NULL,
  classroom_id INTEGER NOT NULL,
  session_date TEXT NOT NULL,
  start_time TEXT NOT NULL,
  end_time TEXT NOT NULL,
  late_after_minutes INTEGER NOT NULL DEFAULT 10,
  attendance_window_before_minutes INTEGER NOT NULL DEFAULT 10,
  attendance_window_after_minutes INTEGER NOT NULL DEFAULT 20,
  status TEXT NOT NULL DEFAULT 'SCHEDULED' CHECK(status IN ('SCHEDULED','ACTIVE','COMPLETED','CANCELLED')),
  UNIQUE(course_id, session_date, start_time),
  FOREIGN KEY(course_id) REFERENCES courses(course_id),
  FOREIGN KEY(classroom_id) REFERENCES classrooms(classroom_id)
);

CREATE TABLE classrooms (
  classroom_id INTEGER PRIMARY KEY AUTOINCREMENT,
  building_name TEXT NOT NULL,
  room_number TEXT NOT NULL,
  floor TEXT,
  wifi_bssid TEXT,
  UNIQUE(building_name, room_number)
);

CREATE TABLE correction_requests(request_id INTEGER PRIMARY KEY,student_id INTEGER NOT NULL REFERENCES users(user_id),
            session_id INTEGER NOT NULL REFERENCES class_sessions(session_id),requested_status TEXT NOT NULL,reason TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'PENDING',reviewed_by INTEGER REFERENCES users(user_id),review_reason TEXT,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,reviewed_at TEXT);

CREATE TABLE courses (
  course_id INTEGER PRIMARY KEY AUTOINCREMENT,
  course_code TEXT NOT NULL UNIQUE,
  course_name TEXT NOT NULL,
  professor_id INTEGER NOT NULL,
  semester TEXT,
  academic_year INTEGER,
  created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  FOREIGN KEY(professor_id) REFERENCES users(user_id)
);

CREATE TABLE detection_logs (
  detection_id INTEGER PRIMARY KEY AUTOINCREMENT,
  student_id INTEGER NOT NULL,
  session_id INTEGER NOT NULL,
  beacon_id INTEGER NOT NULL,
  rssi INTEGER NOT NULL,
  detected_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  wifi_bssid TEXT,
  device_hash TEXT,
  validation_result TEXT CHECK(validation_result IN ('ACCEPTED','REJECTED','PENDING')) DEFAULT 'PENDING',
  rejection_reason TEXT,
  FOREIGN KEY(student_id) REFERENCES users(user_id),
  FOREIGN KEY(session_id) REFERENCES class_sessions(session_id),
  FOREIGN KEY(beacon_id) REFERENCES beacons(beacon_id)
);

CREATE TABLE enrollments (
  enrollment_id INTEGER PRIMARY KEY AUTOINCREMENT,
  course_id INTEGER NOT NULL,
  student_id INTEGER NOT NULL,
  enrolled_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  status TEXT NOT NULL DEFAULT 'ACTIVE' CHECK(status IN ('ACTIVE','DROPPED')),
  UNIQUE(course_id, student_id),
  FOREIGN KEY(course_id) REFERENCES courses(course_id) ON DELETE CASCADE,
  FOREIGN KEY(student_id) REFERENCES users(user_id) ON DELETE CASCADE
);

CREATE TABLE "legacy_attendance_events" (

    id INTEGER PRIMARY KEY AUTOINCREMENT,

    student_id INTEGER NOT NULL,

    session_id INTEGER NOT NULL,

    timestamp DATETIME NOT NULL,

    confidence_score REAL NOT NULL,

    sensor_pair_id TEXT NOT NULL,

    status TEXT NOT NULL,

    FOREIGN KEY (student_id) REFERENCES "legacy_students"(id),

    FOREIGN KEY (session_id) REFERENCES "legacy_sessions"(id)

);

CREATE TABLE "legacy_sessions" (

    id INTEGER PRIMARY KEY AUTOINCREMENT,

    course_name TEXT NOT NULL,

    session_date DATE NOT NULL,

    start_time TEXT NOT NULL,

    end_time TEXT NOT NULL

);

CREATE TABLE "legacy_students" (

    id INTEGER PRIMARY KEY AUTOINCREMENT,

    student_id TEXT UNIQUE NOT NULL,

    name TEXT NOT NULL,

    ble_token TEXT

);

CREATE TABLE session_roster_members(session_id INTEGER NOT NULL REFERENCES class_sessions(session_id),
            student_id INTEGER NOT NULL REFERENCES users(user_id), PRIMARY KEY(session_id,student_id));

CREATE TABLE session_roster_snapshots(session_id INTEGER PRIMARY KEY REFERENCES class_sessions(session_id),
            captured_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);

CREATE TABLE users (
  user_id INTEGER PRIMARY KEY AUTOINCREMENT,
  university_id TEXT NOT NULL UNIQUE,
  full_name TEXT NOT NULL,
  email TEXT UNIQUE,
  password_hash TEXT,
  role TEXT NOT NULL CHECK(role IN ('STUDENT','PROFESSOR','ADMIN')),
  device_hash TEXT UNIQUE,
  is_active INTEGER NOT NULL DEFAULT 1 CHECK(is_active IN (0,1)),
  created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX idx_attendance_session_status ON attendance(session_id, status);

CREATE INDEX idx_auth_sessions_expiry ON auth_sessions(expires_at);

CREATE INDEX idx_auth_sessions_user ON auth_sessions(user_id);

CREATE INDEX idx_detection_student_session ON detection_logs(student_id, session_id, detected_at);

CREATE INDEX idx_enrollments_student ON enrollments(student_id);

CREATE INDEX idx_sessions_date ON class_sessions(session_date, start_time);

CREATE INDEX movement_history ON attendance_movements(session_id,student_id,movement_id);

CREATE UNIQUE INDEX one_pending_correction ON correction_requests(student_id,session_id) WHERE status='PENDING';

CREATE VIEW professor_attendance_view AS
SELECT cs.session_id, c.course_code, c.course_name, cs.session_date, cs.start_time, cs.end_time,
       u.university_id AS student_university_id, u.full_name,
       a.status, a.entry_time, a.exit_time, a.verification_method
FROM attendance a
JOIN users u ON u.user_id=a.student_id
JOIN class_sessions cs ON cs.session_id=a.session_id
JOIN courses c ON c.course_id=cs.course_id;

CREATE VIEW session_summary_view AS
SELECT cs.session_id, c.course_name, cs.session_date,
       COUNT(a.attendance_id) AS total_students,
       SUM(CASE WHEN a.status='PRESENT' THEN 1 ELSE 0 END) AS present,
       SUM(CASE WHEN a.status='LATE' THEN 1 ELSE 0 END) AS late,
       SUM(CASE WHEN a.status='ABSENT' THEN 1 ELSE 0 END) AS absent,
       SUM(CASE WHEN a.status='LEFT_EARLY' THEN 1 ELSE 0 END) AS left_early,
       SUM(CASE WHEN a.status='EXCUSED' THEN 1 ELSE 0 END) AS excused
FROM class_sessions cs
JOIN courses c ON c.course_id=cs.course_id
LEFT JOIN attendance a ON a.session_id=cs.session_id
GROUP BY cs.session_id, c.course_name, cs.session_date;
