import sqlite3
import pytest
from fastapi.testclient import TestClient
from app import create_app
from db import open_database
from auth import hash_password, initialize_auth, set_account_password, token_hash
import time

SCHEMA = """
    CREATE TABLE users(user_id INTEGER PRIMARY KEY, university_id TEXT, full_name TEXT, role TEXT, is_active INTEGER, password_hash TEXT, device_hash TEXT);
    CREATE TABLE courses(course_id INTEGER PRIMARY KEY, course_code TEXT, course_name TEXT, professor_id INTEGER, semester TEXT, academic_year INTEGER);
    CREATE TABLE enrollments(course_id INTEGER, student_id INTEGER, status TEXT);
    CREATE TABLE class_sessions(session_id INTEGER PRIMARY KEY, course_id INTEGER, classroom_id INTEGER, session_date TEXT, start_time TEXT, end_time TEXT, status TEXT);
    CREATE TABLE attendance(attendance_id INTEGER PRIMARY KEY, student_id INTEGER, session_id INTEGER, status TEXT, entry_time TEXT, exit_time TEXT, verification_method TEXT);
    INSERT INTO users VALUES (1,'S1','Student One','STUDENT',1,'secret','device'),(2,'S2','Student Two','STUDENT',1,'secret','device2'),(3,'P1','Professor','PROFESSOR',1,'secret',NULL),(4,'S4','Inactive','STUDENT',0,NULL,NULL),(5,'S5','Former Student','STUDENT',0,NULL,NULL);
    INSERT INTO courses VALUES (1,'SE101','Software Engineering',3,'Fall',2026);
    INSERT INTO enrollments VALUES (1,1,'ACTIVE'),(1,2,'ACTIVE'),(1,5,'DROPPED');
    INSERT INTO class_sessions VALUES (1,1,1,'2026-09-22','10:00:00','11:30:00','COMPLETED'),(2,1,1,'2026-09-23','10:00:00','11:30:00','ACTIVE'),(3,1,1,'2026-09-24','10:00:00','11:30:00','CANCELLED');
    INSERT INTO attendance VALUES (1,1,1,'PRESENT','2026-09-22 10:00:00','2026-09-22 11:30:00','BLE'),(2,5,1,'LATE','2026-09-22 10:15:00',NULL,'BLE');
  """

@pytest.fixture(scope="session")
def encoded_password():
    return hash_password("Test-only-password-2026")

@pytest.fixture
def database(tmp_path, encoded_password):
    path = tmp_path / "attendance.db"
    with sqlite3.connect(path) as connection:
        connection.executescript(SCHEMA)
        connection.executescript("""
            ALTER TABLE users ADD COLUMN updated_at TEXT;
            CREATE UNIQUE INDEX unique_enrollment ON enrollments(course_id, student_id);
            INSERT INTO users(user_id, university_id, full_name, role, is_active) VALUES
                (6, 'P2', 'Other Professor', 'PROFESSOR', 1),
                (7, 'S7', 'Other Student', 'STUDENT', 1),
                (8, 'S8', 'Unenrolled Student', 'STUDENT', 1),
                (9, 'A1', 'Admin', 'ADMIN', 1);
            INSERT INTO courses VALUES (2, 'OTHER', 'Other Course', 6, 'Fall', 2026);
            INSERT INTO enrollments VALUES (2, 7, 'ACTIVE');
            INSERT INTO class_sessions VALUES (4, 2, 1, '2026-09-22', '12:00:00', '13:00:00', 'COMPLETED');
            INSERT INTO attendance VALUES (3, 7, 4, 'PRESENT', '2026-09-22 12:00:00', NULL, 'BLE');
        """)
        connection.executescript("""
            CREATE TABLE classrooms(classroom_id INTEGER PRIMARY KEY, building_name TEXT, room_number TEXT, floor TEXT, wifi_bssid TEXT);
            INSERT INTO classrooms VALUES (1, 'Building', '101', '1', 'private-bssid'), (2, 'Building', '102', '1', NULL);
            ALTER TABLE class_sessions ADD COLUMN late_after_minutes INTEGER NOT NULL DEFAULT 10;
            ALTER TABLE class_sessions ADD COLUMN attendance_window_before_minutes INTEGER NOT NULL DEFAULT 15;
            ALTER TABLE class_sessions ADD COLUMN attendance_window_after_minutes INTEGER NOT NULL DEFAULT 30;
            CREATE UNIQUE INDEX unique_session ON class_sessions(course_id, session_date, start_time);
        """)
        connection.execute("UPDATE users SET password_hash = ?", (encoded_password,))
    initialize_auth(path)
    return path

@pytest.fixture
def client(database):
    with TestClient(create_app(database)) as test_client:
        result = test_client.post("/api/auth/login", data={"username": "P1", "password": "Test-only-password-2026"})
        assert result.status_code == 200
        test_client.headers["Authorization"] = "Bearer " + result.json()["access_token"]
        yield test_client

def test_health(client):
    assert client.get("/api/health").json() == {"status": "ok", "database": "connected", "mode": "authenticated"}

def test_students_pagination_and_private_fields(client):
    response = client.get("/api/students?limit=1&page=2")
    assert response.status_code == 200
    result = response.json()
    assert result["pagination"]["total"] == 2
    assert result["data"][0]["user_id"] == 2
    assert set(result["data"][0]) == {"user_id", "university_id", "full_name"}

@pytest.mark.parametrize("path", [
    "/api/students?limit=101", "/api/students?page=0",
    "/api/students?limit=1&limit=2", "/api/students?page=1&page=2",
    "/api/students?page=9007199254740991", "/api/students?limit=1.5",
    "/api/sessions/1abc/attendance", "/api/sessions/1%20OR%201=1/attendance",
])
def test_invalid_inputs(client, path):
    response = client.get(path)
    assert response.status_code == 400
    assert "error" in response.json()

def test_completed_attendance_and_times(client):
    result = client.get("/api/sessions/1/attendance").json()
    assert len(result["data"]) == 3
    assert result["data"][0]["entry_time"] == "2026-09-22 10:00:00"
    assert result["data"][0]["exit_time"] == "2026-09-22 11:30:00"
    assert result["data"][0]["inferred"] is False
    assert result["data"][1]["status"] == "ABSENT"
    assert result["data"][1]["inferred"] is True
    assert result["data"][1]["entry_time"] is None
    assert result["data"][2]["status"] == "LATE"
    summary = client.get("/api/sessions/1/summary").json()["summary"]
    assert summary == {"total_students": 3, "present": 1, "late": 1, "absent": 1,
                       "left_early": 0, "excused": 0, "pending": 0, "not_applicable": 0}

def test_no_premature_absence(client):
    active = client.get("/api/sessions/2/summary").json()["summary"]
    assert active["pending"] == 2
    assert active["absent"] == 0
    cancelled = client.get("/api/sessions/3/summary").json()["summary"]
    assert cancelled["not_applicable"] == 2
    assert cancelled["absent"] == 0

def test_json_not_found(client):
    response = client.get("/api/sessions/999/attendance")
    assert response.status_code == 404
    assert response.json() == {"error": "Session not found."}
    assert client.get("/missing").status_code == 404
    assert client.get("/missing").json() == {"error": "Endpoint not found."}

def test_courses_sessions_and_docs(client):
    assert client.get("/api/courses").json()["data"][0]["course_code"] == "SE101"
    assert len(client.get("/api/sessions").json()["data"]) == 3
    assert client.get("/docs").status_code == 200
    assert "/api/students" in client.get("/openapi.json").json()["paths"]

def test_missing_database_fails_without_creating_file(tmp_path):
    path = tmp_path / "missing.db"
    with pytest.raises(FileNotFoundError), TestClient(create_app(path)):
        pass
    assert not path.exists()

def test_schema_mismatch_fails_at_startup(tmp_path):
    path = tmp_path / "wrong.db"
    sqlite3.connect(path).close()
    with pytest.raises(RuntimeError, match="schema mismatch"), TestClient(create_app(path)):
        pass

def test_database_connection_is_read_only(database):
    with open_database(database) as connection:
        with pytest.raises(sqlite3.OperationalError, match="readonly"):
            connection.execute("DELETE FROM users")

PASSWORD = "Test-only-password-2026"

def login_as(client, username, password=PASSWORD):
    response = client.post("/api/auth/login", data={"username": username, "password": password})
    assert response.status_code == 200, response.text
    return {"Authorization": "Bearer " + response.json()["access_token"]}

def test_every_data_route_requires_login(database):
    with TestClient(create_app(database)) as guest:
        for path in ["/api/students", "/api/courses", "/api/sessions", "/api/me/attendance",
                     "/api/auth/me", "/api/sessions/1/attendance", "/api/sessions/1/summary",
                     "/api/courses/1/students"]:
            assert guest.get(path).status_code == 401
        assert guest.post("/api/courses/1/enrollments", json={"university_id": "S8"}).status_code == 401
        assert guest.patch("/api/courses/1/enrollments/1", json={"status": "DROPPED"}).status_code == 401
        assert guest.post("/api/auth/logout").status_code == 401
        assert guest.post("/api/auth/change-password", json={"current_password": PASSWORD, "new_password": "New-password-2026"}).status_code == 401
        assert guest.get("/api/health").status_code == 200

def test_login_invalid_unknown_inactive_and_unset(client, database):
    wrong = client.post("/api/auth/login", data={"username": "S1", "password": "wrong"})
    unknown = client.post("/api/auth/login", data={"username": "not-a-user", "password": "wrong"})
    inactive = client.post("/api/auth/login", data={"username": "S4", "password": PASSWORD})
    with sqlite3.connect(database) as connection:
        connection.execute("UPDATE users SET password_hash = NULL WHERE user_id = 8")
    unset = client.post("/api/auth/login", data={"username": "S8", "password": PASSWORD})
    assert wrong.status_code == unknown.status_code == inactive.status_code == unset.status_code == 401
    assert wrong.json() == unknown.json() == inactive.json() == unset.json()

def test_login_token_storage_and_me(client, database):
    headers = login_as(client, "S1")
    token = headers["Authorization"].split()[1]
    me = client.get("/api/auth/me", headers=headers).json()["data"]
    assert me == {"user_id": 1, "university_id": "S1", "full_name": "Student One", "role": "STUDENT"}
    with sqlite3.connect(database) as connection:
        stored = connection.execute("SELECT token_hash, expires_at - created_at FROM auth_sessions WHERE user_id = 1").fetchone()
        password = connection.execute("SELECT password_hash FROM users WHERE user_id = 1").fetchone()[0]
    assert stored == (token_hash(token), 1800)
    assert stored[0] != token
    assert password.startswith("$argon2id$")
    assert PASSWORD not in password

def test_student_sees_only_self(client):
    headers = login_as(client, "S1")
    report = client.get("/api/sessions/1/attendance", headers=headers).json()
    assert [row["student_id"] for row in report["data"]] == [1]
    history = client.get("/api/me/attendance", headers=headers).json()["data"]
    assert len(history) == 3
    assert all(row["student_id"] == 1 for row in history)
    assert client.get("/api/students", headers=headers).status_code == 403
    assert client.get("/api/sessions/1/summary", headers=headers).status_code == 403
    assert client.get("/api/courses/1/students", headers=headers).status_code == 403
    assert client.post("/api/courses/1/enrollments", headers=headers, json={"university_id": "S8"}).status_code == 403

def test_student_cannot_access_other_course_or_spoof_identity(client):
    headers = login_as(client, "S1")
    assert [r["course_id"] for r in client.get("/api/courses", headers=headers).json()["data"]] == [1]
    assert [r["session_id"] for r in client.get("/api/sessions", headers=headers).json()["data"]] == [3, 2, 1]
    assert client.get("/api/sessions/4/attendance", headers=headers).status_code == 404
    data = client.get("/api/sessions/1/attendance?student_id=2", headers=headers).json()["data"]
    assert [row["student_id"] for row in data] == [1]

def test_unenrolled_student_has_no_course_data(client):
    headers = login_as(client, "S8")
    for path in ["/api/courses", "/api/sessions", "/api/me/attendance"]:
        assert client.get(path, headers=headers).json()["data"] == []
    assert client.get("/api/sessions/1/attendance", headers=headers).status_code == 404

def test_professor_cannot_access_or_modify_another_course(client):
    assert client.get("/api/sessions/4/attendance").status_code == 404
    assert client.get("/api/sessions/4/summary").status_code == 404
    assert client.get("/api/courses/2/students").status_code == 404
    assert client.post("/api/courses/2/enrollments", json={"university_id": "S1"}).status_code == 404
    assert client.patch("/api/courses/2/enrollments/7", json={"status": "DROPPED"}).status_code == 404
    assert {r["user_id"] for r in client.get("/api/students").json()["data"]} == {1, 2}
    headers = login_as(client, "P2")
    assert {r["user_id"] for r in client.get("/api/students", headers=headers).json()["data"]} == {7}

def test_enrollment_is_idempotent_and_student_access_follows_status(client, database):
    headers = login_as(client, "S8")
    for _ in range(2):
        assert client.post("/api/courses/1/enrollments", json={"university_id": "S8"}).status_code == 200
    # New enrollment applies to active meetings, not frozen completed rosters.
    assert client.get("/api/sessions/1/attendance", headers=headers).status_code == 404
    with sqlite3.connect(database) as connection:
        assert connection.execute("SELECT COUNT(*) FROM enrollments WHERE course_id = 1 AND student_id = 8").fetchone()[0] == 1
    assert client.get("/api/sessions/2/attendance", headers=headers).status_code == 200
    assert client.patch("/api/courses/1/enrollments/8", json={"status": "DROPPED"}).status_code == 200
    assert client.get("/api/sessions/2/attendance", headers=headers).status_code == 404
    assert client.patch("/api/courses/1/enrollments/8", json={"status": "ACTIVE"}).status_code == 200
    assert client.get("/api/sessions/2/attendance", headers=headers).status_code == 200
    for university_id in ["unknown", "P1", "S4"]:
        assert client.post("/api/courses/1/enrollments", json={"university_id": university_id}).status_code == 404

def test_dropped_student_retains_own_recorded_attendance(client):
    headers = login_as(client, "S1")
    assert client.patch("/api/courses/1/enrollments/1", json={"status": "DROPPED"}).status_code == 200
    assert client.get("/api/sessions/1/attendance", headers=headers).status_code == 200
    assert client.get("/api/sessions/2/attendance", headers=headers).status_code == 404
    assert len(client.get("/api/me/attendance", headers=headers).json()["data"]) == 1

def test_admin_has_global_scope(client):
    headers = login_as(client, "A1")
    assert len(client.get("/api/courses", headers=headers).json()["data"]) == 2
    assert client.get("/api/sessions/4/summary", headers=headers).status_code == 200
    assert client.get("/api/students", headers=headers).json()["pagination"]["total"] == 4

def test_logout_and_tampering(client):
    headers = login_as(client, "S1")
    token = headers["Authorization"].split()[1]
    altered = ("A" if token[0] != "A" else "B") + token[1:]
    assert client.get("/api/auth/me", headers={"Authorization": "Bearer " + altered}).status_code == 401
    assert client.post("/api/auth/logout", headers=headers).status_code == 200
    assert client.get("/api/auth/me", headers=headers).status_code == 401

def test_expired_and_disabled_sessions_are_rejected(client, database):
    headers = login_as(client, "S1")
    with sqlite3.connect(database) as connection:
        connection.execute("UPDATE auth_sessions SET created_at = ?, expires_at = ? WHERE user_id = 1",
                           (int(time.time()) - 100, int(time.time()) - 1))
    assert client.get("/api/auth/me", headers=headers).status_code == 401
    headers = login_as(client, "S1")
    with sqlite3.connect(database) as connection:
        connection.execute("UPDATE users SET is_active = 0 WHERE user_id = 1")
    assert client.get("/api/auth/me", headers=headers).status_code == 401

def test_password_change_revokes_every_session(client):
    headers = login_as(client, "S1")
    other_session = login_as(client, "S1")
    response = client.post("/api/auth/change-password", headers=headers,
        json={"current_password": PASSWORD, "new_password": "Changed-password-2026"})
    assert response.status_code == 200
    for old_headers in [headers, other_session]:
        assert client.get("/api/auth/me", headers=old_headers).status_code == 401
    assert client.post("/api/auth/login", data={"username": "S1", "password": PASSWORD}).status_code == 401
    new_headers = login_as(client, "S1", "Changed-password-2026")
    assert client.get("/api/auth/me", headers=new_headers).status_code == 200

def test_wrong_current_password_changes_nothing(client):
    headers = login_as(client, "S1")
    response = client.post("/api/auth/change-password", headers=headers,
        json={"current_password": "wrong-password", "new_password": "Changed-password-2026"})
    assert response.status_code == 400
    assert client.get("/api/auth/me", headers=headers).status_code == 200

def test_validation_does_not_echo_passwords(client):
    secret = "x" * 129
    response = client.post("/api/auth/login", data={"username": "S1", "password": secret})
    assert response.status_code == 422
    assert secret not in response.text
    response = client.post("/api/auth/change-password", json={"current_password": PASSWORD, "new_password": "short"})
    assert response.status_code == 422
    assert PASSWORD not in response.text
    assert '"input"' not in response.text
    assert client.post("/api/courses/1/enrollments", json={"university_id": "S8", "role": "ADMIN"}).status_code == 422

def test_local_password_setup_and_reset_revokes_login(client, database):
    headers = login_as(client, "S8")
    user = set_account_password(database, "S8", "Locally-set-password")
    assert user["university_id"] == "S8"
    assert client.get("/api/auth/me", headers=headers).status_code == 401
    headers = login_as(client, "S8", "Locally-set-password")
    assert client.get("/api/auth/me", headers=headers).status_code == 200
    with pytest.raises(ValueError):
        set_account_password(database, "S8", "short")

def test_login_throttling(client):
    client.app.state.auth.limiter.limit = 2
    client.app.state.auth.limiter.attempts.clear()
    for _ in range(2):
        assert client.post("/api/auth/login", data={"username": "missing", "password": "bad"}).status_code == 401
    response = client.post("/api/auth/login", data={"username": "missing", "password": "bad"})
    assert response.status_code == 429
    assert response.headers["Retry-After"] == "60"

def test_failed_write_rolls_back(database):
    with pytest.raises(RuntimeError):
        with open_database(database, write=True) as connection:
            connection.execute("UPDATE users SET full_name = 'Wrong' WHERE user_id = 1")
            raise RuntimeError("Abort transaction")
    with open_database(database) as connection:
        assert connection.execute("SELECT full_name FROM users WHERE user_id = 1").fetchone()[0] == "Student One"

def test_schema_migration_is_repeatable(database):
    initialize_auth(database)
    initialize_auth(database)
    with open_database(database) as connection:
        assert connection.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 9
