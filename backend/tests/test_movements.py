import sqlite3
from uuid import uuid4
from concurrent.futures import ThreadPoolExecutor
from movements import initialize_movements
from test_api import client, database, encoded_password, login_as


def post(client, action, student=1, session=2, key=None, headers=None):
    return client.post(f"/api/sessions/{session}/students/{student}/movements", json={"action":action,"request_id":key or str(uuid4())}, headers=headers or {})


def row(client, student=1):
    return next(r for r in client.get("/api/sessions/2/attendance").json()["data"] if r["student_id"]==student)


def test_entry_exit_reentry_finalization(client):
    assert post(client,"EXIT").status_code==409
    first=post(client,"ENTRY").json()["data"]
    assert first["event_type"]=="FIRST_ENTRY"
    assert post(client,"ENTRY").status_code==409
    assert post(client,"EXIT").json()["data"]["event_type"]=="TEMPORARY_EXIT"
    assert row(client)["exit_time"] is None
    assert post(client,"EXIT").status_code==409
    assert post(client,"ENTRY").json()["data"]["event_type"]=="RE_ENTRY"
    assert row(client)["temporary_exit_time"] is None
    last=post(client,"EXIT").json()["data"]
    assert client.post("/api/sessions/2/close").status_code==200
    report=row(client)
    assert report["entry_time"]==first["occurred_at"]
    assert report["final_exit_time"]==last["occurred_at"]
    assert [e["event_type"] for e in report["movements"]]==["FIRST_ENTRY","TEMPORARY_EXIT","RE_ENTRY","FINAL_EXIT"]
    assert client.post("/api/sessions/2/close").status_code==200
    assert len(row(client)["movements"])==4
    assert post(client,"ENTRY").status_code==409


def test_close_does_not_invent_departure(client):
    post(client,"ENTRY")
    client.post("/api/sessions/2/close")
    assert row(client)["final_exit_time"] is None
    assert row(client)["movement_closed"] is True
    assert len(row(client)["movements"])==1


def test_idempotent_retries_and_concurrent_entries(client):
    key=str(uuid4())
    with ThreadPoolExecutor(max_workers=2) as pool:
        results=list(pool.map(lambda _:post(client,"ENTRY",key=key),range(2)))
    assert all(r.status_code==200 for r in results)
    assert len(row(client)["movements"])==1
    assert post(client,"EXIT",key=key).status_code==409
    exit_key=str(uuid4())
    post(client,"EXIT",key=exit_key)
    client.post("/api/sessions/2/close")
    assert post(client,"EXIT",key=exit_key).json()["data"]["event_type"]=="FINAL_EXIT"


def test_movement_permissions_and_student_privacy(client):
    assert post(client,"ENTRY",headers=login_as(client,"S1")).status_code==403
    assert post(client,"ENTRY",headers=login_as(client,"P2")).status_code==404
    assert post(client,"ENTRY",student=8).status_code==404
    assert post(client,"ENTRY",session=1).status_code==409
    post(client,"ENTRY",student=1)
    post(client,"ENTRY",student=2)
    result=client.get("/api/me/attendance",headers=login_as(client,"S1")).json()["data"]
    assert all(r["student_id"]==1 for r in result)
    assert all(e["student_id"]==1 for r in result for e in r["movements"])


def test_legacy_records_unchanged(client,database):
    with sqlite3.connect(database) as c:
        before=c.execute('SELECT * FROM attendance WHERE session_id=1').fetchall()
    data=client.get('/api/sessions/1/attendance').json()['data']
    assert all(not r['movements'] for r in data)
    with sqlite3.connect(database) as c:
        assert c.execute('SELECT * FROM attendance WHERE session_id=1').fetchall()==before


def test_migrate_existing_manual_movements(database):
    with sqlite3.connect(database) as c:
        c.executescript("""
            CREATE TABLE attendance_movements (
                movement_id INTEGER PRIMARY KEY, session_id INTEGER NOT NULL,
                student_id INTEGER NOT NULL, event_type TEXT NOT NULL, occurred_at TEXT NOT NULL,
                recorded_by INTEGER NOT NULL, request_id TEXT NOT NULL UNIQUE,
                source TEXT NOT NULL DEFAULT 'MANUAL' CHECK(source='MANUAL')
            );
            CREATE INDEX movement_history ON attendance_movements(session_id,student_id,movement_id);
            INSERT INTO attendance_movements VALUES
                (10,2,1,'FIRST_ENTRY','2026-09-23T10:00:00+09:00',3,'legacy-request-example','MANUAL');
        """)
        expected = c.execute('SELECT * FROM attendance_movements').fetchall()
    initialize_movements(database)
    initialize_movements(database)
    with sqlite3.connect(database) as c:
        assert c.execute('SELECT * FROM attendance_movements').fetchall() == expected
