"""Session lifecycle, booking conflict and access-control tests."""
import sqlite3
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

from app import create_app
from test_api import client, database, encoded_password, login_as

def payload(**changes):
    return {"course_id": 1, "classroom_id": 1, "session_date": "2026-10-01",
            "start_time": "10:00", "end_time": "11:30", **changes}

def create(client, **changes):
    response = client.post("/api/sessions", json=payload(**changes))
    assert response.status_code == 201, response.text
    return response.json()["data"]["session_id"]

def test_create_detail_and_rules(client):
    identifier = create(client)
    detail = client.get(f"/api/sessions/{identifier}").json()["data"]
    assert detail["status"] == "SCHEDULED"
    assert detail["start_time"] == "10:00:00"
    assert detail["late_after_minutes"] == 10
    assert detail["attendance_window_before_minutes"] == 15
    assert detail["attendance_window_after_minutes"] == 30
    assert "professor_id" not in detail
    room = client.get("/api/classrooms").json()["data"][0]
    assert room["classroom_id"] == 1
    assert "wifi_bssid" not in room

@pytest.mark.parametrize("changes", [
    {"session_date": "2026-02-30"}, {"session_date": "22/09/2026"},
    {"start_time": "24:00"}, {"start_time": "10:00Z"},
    {"start_time": "10:60"}, {"start_time": "10:00:60"}, {"end_time": "24:00"},
    {"start_time": "11:30"}, {"start_time": "12:00"},
    {"end_time": "09:00"}, {"start_time": "1:00"},
    {"late_after_minutes": -1}, {"late_after_minutes": 91},
    {"attendance_window_before_minutes": 241},
    {"attendance_window_after_minutes": -1},
    {"course_id": True}, {"course_id": "1"}, {"classroom_id": 0},
    {"status": "ACTIVE"}, {"session_id": 100},
])
def test_invalid_schedule(client, changes):
    assert client.post("/api/sessions", json=payload(**changes)).status_code == 422

def test_unknown_course_and_classroom(client):
    assert client.post("/api/sessions", json=payload(course_id=999)).status_code == 404
    assert client.post("/api/sessions", json=payload(classroom_id=999)).status_code == 404

def test_duplicate_and_overlapping_schedules(client):
    create(client)
    assert client.post("/api/sessions", json=payload(start_time="10:00:00")).status_code == 409
    assert client.post("/api/sessions", json=payload(start_time="11:00", end_time="12:00")).status_code == 409
    assert client.post("/api/sessions", json=payload(start_time="09:00", end_time="10:01")).status_code == 409
    # Adjacent sessions are allowed.
    assert client.post("/api/sessions", json=payload(start_time="11:30", end_time="12:30")).status_code == 201

def test_conflicts_across_professors_and_rooms(client, database):
    create(client)
    other = login_as(client, "P2")
    assert client.post("/api/sessions", headers=other, json=payload(course_id=2)).status_code == 409
    with sqlite3.connect(database) as connection:
        connection.execute("INSERT INTO courses VALUES (3, 'SECOND', 'Same Professor', 3, 'Fall', 2026)")
    assert client.post("/api/sessions", json=payload(course_id=3, classroom_id=2)).status_code == 409
    # Another professor in another classroom may use the same time.
    assert client.post("/api/sessions", headers=other, json=payload(course_id=2, classroom_id=2)).status_code == 201

def test_lifecycle_and_idempotency(client):
    identifier = create(client)
    assert client.post(f"/api/sessions/{identifier}/close").status_code == 409
    # Existing fixture session 2 is active; only one may use this professor/classroom.
    assert client.post(f"/api/sessions/{identifier}/start").status_code == 409
    assert client.post("/api/sessions/2/close").status_code == 200
    for _ in range(2):
        response = client.post(f"/api/sessions/{identifier}/start")
        assert response.status_code == 200
        assert response.json()["data"]["status"] == "ACTIVE"
    assert client.post(f"/api/sessions/{identifier}/cancel").status_code == 409
    for _ in range(2):
        response = client.post(f"/api/sessions/{identifier}/close")
        assert response.status_code == 200
        assert response.json()["data"]["status"] == "COMPLETED"
    assert client.post(f"/api/sessions/{identifier}/start").status_code == 409
    assert client.post(f"/api/sessions/{identifier}/cancel").status_code == 409

def test_cancel_scheduled_session(client):
    identifier = create(client)
    for _ in range(2):
        response = client.post(f"/api/sessions/{identifier}/cancel")
        assert response.status_code == 200
        assert response.json()["data"]["status"] == "CANCELLED"
    assert client.post(f"/api/sessions/{identifier}/start").status_code == 409
    assert client.post(f"/api/sessions/{identifier}/close").status_code == 409
    summary = client.get(f"/api/sessions/{identifier}/summary").json()["summary"]
    assert summary["not_applicable"] == 2
    assert summary["absent"] == 0

def test_cannot_cancel_session_with_attendance(client, database):
    identifier = create(client)
    with sqlite3.connect(database) as connection:
        connection.execute("INSERT INTO attendance(student_id, session_id, status) VALUES (1, ?, 'EXCUSED')", (identifier,))
    assert client.post(f"/api/sessions/{identifier}/cancel").status_code == 409
    assert client.get(f"/api/sessions/{identifier}").json()["data"]["status"] == "SCHEDULED"

def test_close_preserves_times_and_does_not_create_attendance(client, database):
    identifier = create(client)
    client.post("/api/sessions/2/close")
    client.post(f"/api/sessions/{identifier}/start")
    with sqlite3.connect(database) as connection:
        connection.execute("""INSERT INTO attendance(student_id, session_id, status, entry_time, exit_time, verification_method)
                              VALUES (1, ?, 'PRESENT', '2026-10-01 10:01:00', NULL, 'BLE')""", (identifier,))
    assert client.post(f"/api/sessions/{identifier}/close").status_code == 200
    with sqlite3.connect(database) as connection:
        record = connection.execute("SELECT status, entry_time, exit_time FROM attendance WHERE session_id = ?", (identifier,)).fetchall()
    assert record == [("PRESENT", "2026-10-01 10:01:00", None)]
    summary = client.get(f"/api/sessions/{identifier}/summary").json()["summary"]
    assert summary["present"] == 1
    assert summary["absent"] == 1

def test_students_cannot_manage_sessions(client):
    student = login_as(client, "S1")
    assert client.post("/api/sessions", headers=student, json=payload()).status_code == 403
    assert client.get("/api/classrooms", headers=student).status_code == 403
    for action in ("start", "close", "cancel"):
        assert client.post(f"/api/sessions/2/{action}", headers=student).status_code == 403
    assert client.get("/api/sessions/1", headers=student).status_code == 200
    assert client.get("/api/sessions/4", headers=student).status_code == 404

def test_professor_ownership_and_admin(client):
    other = login_as(client, "P2")
    assert client.post("/api/sessions", headers=other, json=payload()).status_code == 404
    for action in ("start", "close", "cancel"):
        assert client.post(f"/api/sessions/2/{action}", headers=other).status_code == 404
    assert client.get("/api/sessions/2", headers=other).status_code == 404
    admin = login_as(client, "A1")
    assert client.post("/api/sessions/2/close", headers=admin).status_code == 200
    assert client.post("/api/sessions", headers=admin, json=payload()).status_code == 201

def test_new_routes_require_login(database):
    with TestClient(create_app(database)) as guest:
        assert guest.get("/api/classrooms").status_code == 401
        assert guest.get("/api/sessions/1").status_code == 401
        assert guest.post("/api/sessions", json=payload()).status_code == 401
        for action in ("start", "close", "cancel"):
            assert guest.post(f"/api/sessions/1/{action}").status_code == 401

def test_invalid_and_missing_session_ids(client):
    for suffix in ("", "/start", "/close", "/cancel"):
        method = client.get if not suffix else client.post
        assert method("/api/sessions/1abc" + suffix).status_code == 400
        assert method("/api/sessions/999" + suffix).status_code == 404

def test_concurrent_creation_cannot_double_book(client):
    with ThreadPoolExecutor(max_workers=2) as executor:
        responses = list(executor.map(lambda _: client.post("/api/sessions", json=payload()), range(2)))
    assert sorted(response.status_code for response in responses) == [201, 409]

def test_concurrent_start_cannot_activate_two_conflicting_sessions(client):
    first = create(client)
    second = create(client, session_date="2026-10-02")
    client.post("/api/sessions/2/close")
    with ThreadPoolExecutor(max_workers=2) as executor:
        responses = list(executor.map(lambda identifier: client.post(f"/api/sessions/{identifier}/start"), [first, second]))
    assert sorted(response.status_code for response in responses) == [200, 409]

