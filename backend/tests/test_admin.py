import sqlite3
import pytest
from test_api import database, encoded_password, client
from create_admin import create_first_admin

PASSWORD='Test-only-password-2026'

def admin(client):
    result=client.post('/api/auth/login',data={'username':'A1','password':PASSWORD})
    client.headers['Authorization']='Bearer '+result.json()['access_token']
    return client

def test_admin_access(client):
    for path in ('overview','users','courses','classrooms','beacons','audit'):
        assert client.get('/api/admin/'+path).status_code==403
    client.headers.pop('Authorization')
    assert client.get('/api/admin/users').status_code==401
    assert client.get('/admin').status_code==200
    assert "script-src 'self'" in client.get('/admin').headers['content-security-policy']

def test_accounts_security_and_audit(client,database):
    admin(client)
    payload={'university_id':'NEW1','full_name':'New Student','role':'STUDENT','password':PASSWORD}
    response=client.post('/api/admin/users',json=payload)
    assert response.status_code==201
    user=response.json()['data']; identifier=user['user_id']
    assert 'password_hash' not in user
    assert client.post('/api/admin/users',json=payload).status_code==409
    assert client.post('/api/admin/users',json={**payload,'university_id':'NO_PASSWORD','password':None}).status_code==422
    login=client.post('/api/auth/login',data={'username':'NEW1','password':PASSWORD}).json()
    update={k:v for k,v in user.items() if k!='user_id'}
    update['is_active']=False
    assert client.put('/api/admin/users/'+str(identifier),json=update).status_code==200
    assert client.get('/api/auth/me',headers={'Authorization':'Bearer '+login['access_token']}).status_code==401
    assert client.put('/api/admin/users/9',json={'university_id':'A1','full_name':'Admin','role':'ADMIN','is_active':False}).status_code==409
    assert client.put('/api/admin/users/3',json={'university_id':'P1','full_name':'Professor','role':'STUDENT'}).status_code==409
    assert client.put('/api/admin/users/3',json={'university_id':'P1','full_name':'Professor','role':'PROFESSOR','is_active':False}).status_code==409
    audit=client.get('/api/admin/audit').json()['data']
    assert len(audit)==2
    assert PASSWORD not in str(audit) and 'password_hash' not in str(audit)

def test_resources(client,database):
    with sqlite3.connect(database) as c:
        c.execute('''CREATE TABLE beacons(beacon_id INTEGER PRIMARY KEY, classroom_id INTEGER REFERENCES classrooms(classroom_id), beacon_uuid TEXT UNIQUE, label TEXT, major_id INTEGER, minor_id INTEGER, tx_power INTEGER, status TEXT)''')
    admin(client)
    assert client.get('/api/admin/overview').status_code==200
    course={'course_code':'NEW','course_name':'New Course','professor_id':1,'semester':'Fall','academic_year':2026}
    assert client.post('/api/admin/courses',json=course).status_code==422
    course['professor_id']=3
    assert client.post('/api/admin/courses',json=course).status_code==201
    assert client.put('/api/admin/courses/999',json=course).status_code==404
    room=client.post('/api/admin/classrooms',json={'building_name':'Science','room_number':'201','floor':'2'}).json()['data']
    beacon={'classroom_id':room['classroom_id'],'beacon_uuid':'test-device','label':'Door','status':'ACTIVE'}
    response=client.post('/api/admin/beacons',json=beacon)
    assert response.status_code==201
    identifier=response.json()['data']['beacon_id']
    assert client.put('/api/admin/beacons/'+str(identifier),json={**beacon,'status':'MAINTENANCE'}).status_code==200
    assert client.post('/api/admin/beacons',json=beacon).status_code==409
    assert client.post('/api/admin/beacons',json={**beacon,'classroom_id':999}).status_code==422
    assert client.get('/api/admin/audit?limit=0').status_code==422

def test_bootstrap_does_not_promote_existing_users(database):
    with pytest.raises(ValueError):
        create_first_admin(database,'FIRST','First Admin',PASSWORD)
    with sqlite3.connect(database) as c:
        c.execute("DELETE FROM users WHERE role='ADMIN'")
    with pytest.raises(ValueError):
        create_first_admin(database,'S1','First Admin',PASSWORD)
    create_first_admin(database,'FIRST','First Admin',PASSWORD)
    with pytest.raises(ValueError):
        create_first_admin(database,'SECOND','Second Admin',PASSWORD)

def test_admin_enrollment_controls_student_visibility(client,database):
    admin(client)
    assert client.get('/api/students/8/attendance-history').json()['data']==[]
    response=client.post('/api/courses/1/enrollments',json={'university_id':'S8'})
    assert response.status_code==200
    assert client.patch('/api/courses/1/enrollments/8',json={'status':'DROPPED'}).status_code==200
    assert client.patch('/api/courses/1/enrollments/8',json={'status':'ACTIVE'}).status_code==200
    audit=client.get('/api/admin/audit').json()['data']
    assert {r['action'] for r in audit}=={'ENROLL','ENROLLMENT_STATUS'}
    result=client.post('/api/auth/login',data={'username':'S8','password':PASSWORD}).json()
    client.headers['Authorization']='Bearer '+result['access_token']
    assert any(c['course_id']==1 for c in client.get('/api/courses').json()['data'])
    assert client.get('/api/admin/users').status_code==403
    assert client.post('/api/courses/1/enrollments',json={'university_id':'S2'}).status_code==403


def test_admin_session_actions_audited(client):
    admin(client)
    response=client.post('/api/sessions',json={'course_id':1,'classroom_id':1,'session_date':'2099-11-06','start_time':'10:00','end_time':'11:00'})
    assert response.status_code==201
    identifier=response.json()['data']['session_id']
    assert client.post(f'/api/sessions/{identifier}/cancel').status_code==200
    events=client.get('/api/admin/audit').json()['data']
    assert [r['action'] for r in events]==['CANCEL','CREATE']

def test_attendance_decision_reason_role_and_flags(client):
    # Fixture signs in as the course professor.
    path='/api/sessions/1/students/1/decision'
    assert client.put(path,json={'status':'ABSENT','reason':' '}).status_code==422
    assert client.put(path,json={'status':'ABSENT','suspected_cheating':True,'reason':'Device detected while student was not in classroom.'}).status_code==200
    history=client.get('/api/students/1/attendance-history').json()['data']
    row=next(r for r in history if r['session']['session_id']==1)
    assert row['professor_marked_absent'] and row['suspected_cheating']
    assert row['decision']['actor_role']=='PROFESSOR'
    assert row['decision']['reason']=='Device detected while student was not in classroom.'
    admin(client)
    assert client.put(path,json={'status':'PRESENT','suspected_cheating':False,'reason':'Reviewed and resolved the report.'}).status_code==200
    row=next(r for r in client.get('/api/students/1/attendance-history').json()['data'] if r['session']['session_id']==1)
    assert not row['professor_marked_absent'] and not row['suspected_cheating']
    assert client.put('/api/sessions/3/students/1/decision',json={'status':'ABSENT','reason':'Cancelled meeting'}).status_code==409
    result=client.post('/api/auth/login',data={'username':'S1','password':PASSWORD}).json()
    client.headers['Authorization']='Bearer '+result['access_token']
    assert client.put(path,json={'status':'PRESENT','reason':'Student change'}).status_code==403

def test_account_course_list_scoped_and_protected(client):
    assert client.get('/api/admin/users/1/courses').status_code==403
    admin(client)
    result=client.get('/api/admin/users/1/courses').json()
    assert result['course_count']==1
    assert [r['course_id'] for r in result['data']]==[1]
    assert result['data'][0]['professor_name']=='Professor'
    assert client.get('/api/admin/users/3/courses').json()['course_count']==1
    assert client.get('/api/admin/users/8/courses').json()['data']==[]
    assert client.get('/api/admin/users/999/courses').status_code==404


def test_manual_attendance_preserves_times_flags_and_permissions(client,database):
    path='/api/sessions/1/students/1/decision'
    before=client.get('/api/sessions/1/attendance').json()['data'][0]
    assert client.put(path,json={'status':'ABSENT','suspected_cheating':True,'reason':'Concern recorded.'}).status_code==200
    assert client.put(path,json={'status':'LATE','reason':'Professor verified late arrival.'}).status_code==200
    after=client.get('/api/sessions/1/attendance').json()['data'][0]
    assert (before['entry_time'],before['exit_time'])==(after['entry_time'],after['exit_time'])
    assert after['verification_method']=='MANUAL'
    history=client.get('/api/students/1/attendance-history').json()['data']
    record=next(row for row in history if row['session']['session_id']==1)
    assert record['suspected_cheating']
    assert record['decision']['reason']=='Professor verified late arrival.'
    login=client.post('/api/auth/login',data={'username':'P2','password':PASSWORD}).json()
    client.headers['Authorization']='Bearer '+login['access_token']
    assert client.put(path,json={'status':'PRESENT','reason':'Other professor.'}).status_code==404
