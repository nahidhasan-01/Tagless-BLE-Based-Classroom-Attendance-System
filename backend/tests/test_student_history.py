import sqlite3
from test_api import client, database, encoded_password, login_as


def test_history_includes_sessions_and_legacy_timestamps(client):
    result=client.get('/api/students/1/attendance-history')
    assert result.status_code==200
    body=result.json()
    assert body['student']=={'user_id':1,'university_id':'S1','full_name':'Student One'}
    assert [r['session']['session_id'] for r in body['data']]==[3,2,1]
    saved=body['data'][-1]
    assert saved['entry_time']=='2026-09-22 10:00:00'
    assert saved['final_exit_time']=='2026-09-22 11:30:00'
    assert saved['inferred'] is False
    assert body['data'][1]['status']=='PENDING'


def test_history_keeps_dropped_students_recorded_history(client):
    body=client.get('/api/students/5/attendance-history').json()
    assert len(body['data'])==1
    assert body['data'][0]['status']=='LATE'


def test_history_access_and_empty_roster_member(client,database):
    assert client.get('/api/students/1/attendance-history',headers=login_as(client,'S1')).status_code==403
    assert client.get('/api/students/1/attendance-history',headers=login_as(client,'P2')).status_code==404
    assert client.get('/api/students/7/attendance-history').status_code==404
    assert client.get('/api/students/999/attendance-history').status_code==404
    assert client.get('/api/students/1abc/attendance-history').status_code==400
    with sqlite3.connect(database) as c:
        c.execute("INSERT INTO enrollments VALUES (1,8,'DROPPED')")
    assert client.get('/api/students/8/attendance-history').json()['data']==[]


def test_history_never_leaks_other_professor_sessions(client,database):
    with sqlite3.connect(database) as c:
        c.execute("INSERT INTO enrollments VALUES (2,1,'ACTIVE')")
        c.execute("INSERT INTO attendance VALUES (99,1,4,'PRESENT',NULL,NULL,'MANUAL')")
    result=client.get('/api/students/1/attendance-history').json()
    assert all(r['session']['course_id']==1 for r in result['data'])
    admin=client.get('/api/students/1/attendance-history',headers=login_as(client,'A1')).json()
    assert {r['session']['course_id'] for r in admin['data']}=={1,2}
