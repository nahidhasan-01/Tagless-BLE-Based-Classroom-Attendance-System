import sqlite3

import pytest
from fastapi.testclient import TestClient

from app import create_app
from test_api import database, encoded_password


@pytest.fixture
def hardware(database,monkeypatch):
    from datetime import datetime
    monkeypatch.setattr("detections.now_seoul",lambda:datetime.fromisoformat("2026-09-23T10:00:00+09:00"))
    with sqlite3.connect(database) as c:
        c.executescript('''
            CREATE TABLE beacons(beacon_id INTEGER PRIMARY KEY, classroom_id INTEGER, status TEXT);
            INSERT INTO beacons VALUES (1,1,'ACTIVE'),(2,2,'INACTIVE');
            CREATE TABLE detection_logs(detection_id INTEGER PRIMARY KEY,
                student_id INTEGER NOT NULL REFERENCES users(user_id),
                session_id INTEGER NOT NULL REFERENCES class_sessions(session_id),
                beacon_id INTEGER NOT NULL REFERENCES beacons(beacon_id),rssi INTEGER,
                detected_at TEXT,device_hash TEXT,validation_result TEXT,rejection_reason TEXT);
            ALTER TABLE attendance ADD COLUMN first_detection_id INTEGER REFERENCES detection_logs(detection_id);
            ALTER TABLE attendance ADD COLUMN last_detection_id INTEGER REFERENCES detection_logs(detection_id);
            UPDATE users SET device_hash='6A:B4:15:19:61:D3' WHERE user_id=1;
        ''')
    with TestClient(create_app(database)) as client:
        yield client, database


BODY = {'beacon_id': 1, 'rssi': -35, 'tag_id': '6a:b4:15:19:61:d3'}


def test_fixed_token_detection(hardware, monkeypatch):
    client, path = hardware
    monkeypatch.setenv('TAGLESS_DEVICE_KEY_1', 'test-device-key')
    endpoint = '/api/me/attendance-token'
    assert client.post(endpoint).status_code == 401
    login = client.post('/api/auth/login', data={'username': 'S1', 'password': 'Test-only-password-2026'})
    assert login.status_code == 200
    student_headers = {'Authorization': 'Bearer ' + login.json()['access_token']}
    provisioning = client.post(endpoint, headers=student_headers)
    assert provisioning.status_code == 200
    token = provisioning.json()['data']['student_token']
    assert token.startswith('8f34c1a2-') and len(token) == 36
    assert client.post(endpoint, headers=student_headers).json() == provisioning.json()
    body = {'beacon_id': 1, 'rssi': -35, 'student_token': token}
    headers = {'X-Device-Key': 'test-device-key'}
    assert client.post('/api/detections', json=body).status_code == 401
    assert client.post('/api/detections', json=body | {'student_token': 'UNKNOWN_TOKEN'}, headers=headers).status_code == 404
    for mac, result in [('AA:BB:CC:DD:EE:01', 'attendance_recorded'),
                        ('AA:BB:CC:DD:EE:02', 'duplicate_detection')]:
        response = client.post('/api/detections', json=body | {'observed_mac': mac}, headers=headers)
        assert response.status_code == 201
        assert response.json()['data']['result'] == result
    with sqlite3.connect(path) as c:
        assert c.execute('SELECT COUNT(*) FROM attendance WHERE session_id=2 AND student_id=1').fetchone()[0] == 1
        assert c.execute('SELECT observed_mac FROM detection_logs ORDER BY detection_id').fetchall() == [
            ('AA:BB:CC:DD:EE:01',), ('AA:BB:CC:DD:EE:02',),
        ]


def test_detection_and_repeat(hardware):
    client, path = hardware
    first = client.post('/api/detections', json=BODY)
    assert first.status_code == 201
    assert first.json()['data']['attendance_status'] == 'PRESENT'
    with sqlite3.connect(path) as c:
        entry = c.execute('SELECT entry_time FROM attendance WHERE session_id=2 AND student_id=1').fetchone()[0]
    assert client.post('/api/detections', json=BODY).status_code == 201
    with sqlite3.connect(path) as c:
        assert c.execute('SELECT count(*) FROM detection_logs').fetchone()[0] == 2
        assert c.execute('SELECT entry_time,first_detection_id,last_detection_id FROM attendance WHERE session_id=2 AND student_id=1').fetchall() == [(entry, 1, 2)]


def test_ble_exit_and_reentry_after_checkin_window(hardware, monkeypatch):
    from datetime import datetime
    client, path = hardware

    def detect(action, clock):
        stamp = f'2026-09-23T{clock}+09:00'
        monkeypatch.setattr('detections.now_seoul', lambda: datetime.fromisoformat(stamp))
        response = client.post('/api/detections', json=BODY | {'movement': action})
        assert response.status_code == 201
        return response.json()['data']

    assert detect('EXIT', '09:59:00')['movement'] is None
    assert detect('ENTRY', '10:00:00')['movement'] == 'FIRST_ENTRY'
    assert detect('EXIT', '10:40:00')['movement'] == 'TEMPORARY_EXIT'
    assert detect('EXIT', '10:40:05')['movement'] is None
    login = client.post('/api/auth/login', data={'username': 'P1', 'password': 'Test-only-password-2026'})
    client.headers['Authorization'] = 'Bearer ' + login.json()['access_token']
    path_to_report = '/api/sessions/2/attendance'
    record = next(row for row in client.get(path_to_report).json()['data'] if row['student_id'] == 1)
    assert record['temporary_exit_time'] == '2026-09-23T10:40:00+09:00'
    assert record['final_exit_time'] is None
    assert detect('ENTRY', '10:45:00')['movement'] == 'RE_ENTRY'
    assert detect('EXIT', '10:55:00')['movement'] == 'TEMPORARY_EXIT'
    assert client.post('/api/sessions/2/close').status_code == 200
    record = next(row for row in client.get(path_to_report).json()['data'] if row['student_id'] == 1)
    assert record['entry_time'] == '2026-09-23T10:00:00+09:00'
    assert record['final_exit_time'] == '2026-09-23T10:55:00+09:00'
    assert [(event['event_type'], event['source']) for event in record['movements']] == [
        ('FIRST_ENTRY', 'BLE'), ('TEMPORARY_EXIT', 'BLE'), ('RE_ENTRY', 'BLE'), ('FINAL_EXIT', 'BLE'),
    ]
    with sqlite3.connect(path) as c:
        assert c.execute('SELECT count(*) FROM attendance WHERE session_id=2 AND student_id=1').fetchone()[0] == 1


@pytest.mark.parametrize('change,code', [({'tag_id':'00:00:00:00:00:00'},404),
    ({'beacon_id':2},404), ({'rssi':-128},422), ({'beacon_id':True},422),
    ({'tag_id':'invalid'},422)])
def test_invalid_packets(hardware, change, code):
    client, path = hardware
    assert client.post('/api/detections', json=BODY | change).status_code == code
    with sqlite3.connect(path) as c:
        assert c.execute('SELECT count(*) FROM detection_logs').fetchone()[0] == 0


@pytest.mark.parametrize('sql,code', [
    ("UPDATE class_sessions SET status='COMPLETED' WHERE session_id=2",409),
    ("UPDATE enrollments SET status='DROPPED' WHERE student_id=1",403),
    ("UPDATE users SET is_active=0 WHERE user_id=1",404),
    ("UPDATE class_sessions SET status='ACTIVE' WHERE session_id=1",409),
])
def test_ineligible_detection(hardware, sql, code):
    client, path = hardware
    with sqlite3.connect(path) as c:
        c.execute(sql)
    assert client.post('/api/detections', json=BODY).status_code == code


def test_manual_record_preserved(hardware):
    client, path = hardware
    with sqlite3.connect(path) as c:
        c.execute("INSERT INTO attendance(student_id,session_id,status,entry_time,verification_method) VALUES (1,2,'LATE','original','MANUAL')")
    response = client.post('/api/detections', json=BODY)
    assert response.status_code == 201
    assert response.json()['data']['validation_result'] == 'REJECTED'
    with sqlite3.connect(path) as c:
        assert c.execute('SELECT status,entry_time FROM attendance WHERE session_id=2').fetchone() == ('LATE','original')


@pytest.mark.parametrize('stamp,accepted,status',[
 ('2026-09-23T09:49:59+09:00',False,None),
 ('2026-09-23T09:50:00+09:00',True,'PRESENT'),
 ('2026-09-23T10:10:00+09:00',True,'PRESENT'),
 ('2026-09-23T10:10:01+09:00',True,'LATE'),
 ('2026-09-23T10:20:00+09:00',True,'LATE'),
 ('2026-09-23T10:20:01+09:00',False,None),
 ('2026-09-24T10:00:00+09:00',False,None),
])
def test_checkin_window_and_lateness(hardware,monkeypatch,stamp,accepted,status):
    from datetime import datetime
    client,path=hardware
    with sqlite3.connect(path) as c:
        c.execute('UPDATE class_sessions SET attendance_window_before_minutes=10,attendance_window_after_minutes=20 WHERE session_id=2')
    monkeypatch.setattr('detections.now_seoul',lambda:datetime.fromisoformat(stamp))
    result=client.post('/api/detections',json=BODY)
    assert result.status_code==201
    assert result.json()['data']['validation_result']==('ACCEPTED' if accepted else 'REJECTED')
    assert result.json()['data']['attendance_status']==status
    with sqlite3.connect(path) as c:
        assert c.execute('SELECT COUNT(*) FROM attendance WHERE session_id=2').fetchone()[0]==int(accepted)


def test_professor_report_cannot_export_other_course(hardware):
    client,path=hardware
    response=client.post('/api/auth/login',data={'username':'P1','password':'Test-only-password-2026'})
    client.headers['Authorization']='Bearer '+response.json()['access_token']
    assert client.get('/api/professor/export-attendance?course_id=2').status_code==404
    result=client.get('/api/professor/export-attendance?course_id=1')
    assert result.status_code==200
    assert 'Other Student' not in result.text
    assert {row['course_id'] for row in client.get('/api/professor/courses').json()['data']}=={1}
