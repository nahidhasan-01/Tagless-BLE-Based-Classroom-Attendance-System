import sqlite3
from test_api import database,encoded_password,client
from test_admin import admin,PASSWORD

def login(client,identifier):
    result=client.post('/api/auth/login',data={'username':identifier,'password':PASSWORD})
    client.headers['Authorization']='Bearer '+result.json()['access_token']

def test_historical_roster_stable_after_enrollment_changes(client):
    before=client.get('/api/sessions/1/attendance').json()['data']
    assert client.patch('/api/courses/1/enrollments/2',json={'status':'DROPPED'}).status_code==200
    assert client.post('/api/courses/1/enrollments',json={'university_id':'S8'}).status_code==200
    after=client.get('/api/sessions/1/attendance').json()['data']
    assert [r['student_id'] for r in before]==[r['student_id'] for r in after]
    login(client,'S2')
    assert client.get('/api/sessions/1/attendance').status_code==200
    assert len(client.get('/api/me/attendance').json()['data'])==1

def test_term_archive_blocks_mutations_and_preserves_reads(client):
    admin(client)
    term=client.get('/api/admin/terms').json()['data'][0]['term_id']
    assert client.patch('/api/admin/terms/'+str(term),json={'archived':True}).status_code==409
    assert client.post('/api/sessions/2/close').status_code==200
    assert client.patch('/api/admin/terms/'+str(term),json={'archived':True}).status_code==200
    assert client.get('/api/sessions/1/attendance').status_code==200
    assert client.post('/api/courses/1/enrollments',json={'university_id':'S8'}).status_code==409
    assert client.put('/api/sessions/1/students/1/decision',json={'status':'ABSENT','reason':'Test reason'}).status_code==409
    assert client.post('/api/sessions',json={'course_id':1,'classroom_id':1,'session_date':'2099-01-01','start_time':'10:00','end_time':'11:00'}).status_code==409
    assert client.patch('/api/admin/terms/'+str(term),json={'archived':False}).status_code==200

def test_import_atomic_validation_and_required_password_change(client,database):
    admin(client)
    account={'university_id':'CSV1','full_name':'CSV Student','role':'STUDENT','password':PASSWORD}
    assert client.post('/api/admin/import-accounts',json={'accounts':[account,{**account,'university_id':'S1'}]}).status_code==409
    with sqlite3.connect(database) as c:assert not c.execute("SELECT 1 FROM users WHERE university_id='CSV1'").fetchone()
    assert client.post('/api/admin/import-accounts',json={'accounts':[account]}).status_code==201
    login(client,'CSV1')
    assert client.get('/api/auth/security').json()['must_change_password']
    assert client.get('/api/courses').status_code==403
    assert client.post('/api/auth/change-password',json={'current_password':PASSWORD,'new_password':'New-only-password-2027'}).status_code==200
    result=client.post('/api/auth/login',data={'username':'CSV1','password':'New-only-password-2027'})
    client.headers['Authorization']='Bearer '+result.json()['access_token']
    assert client.get('/api/courses').status_code==200

def test_bulk_enrollment_is_atomic_and_does_not_backfill_history(client,database):
    admin(client)
    assert client.post('/api/admin/bulk-enrollment',json={'course_id':1,'university_ids':['S8','UNKNOWN']}).status_code==422
    with sqlite3.connect(database) as c:assert not c.execute('SELECT 1 FROM enrollments WHERE student_id=8 AND course_id=1').fetchone()
    assert client.post('/api/admin/bulk-enrollment',json={'course_id':1,'university_ids':['S8','S8']}).status_code==200
    assert not any(r['student_id']==8 for r in client.get('/api/sessions/1/attendance').json()['data'])

def test_correction_roles_review_and_audit(client):
    login(client,'S1')
    payload={'session_id':1,'requested_status':'EXCUSED','reason':'Medical appointment.'}
    result=client.post('/api/correction-requests',json=payload)
    assert result.status_code==201
    identifier=result.json()['request_id']
    assert client.post('/api/correction-requests',json=payload).status_code==409
    assert client.post(f'/api/correction-requests/{identifier}/review',json={'approved':True,'reason':'Approved'}).status_code==403
    login(client,'P2')
    assert client.get('/api/correction-requests').json()['data']==[]
    assert client.post(f'/api/correction-requests/{identifier}/review',json={'approved':True,'reason':'Approved'}).status_code==404
    login(client,'P1')
    assert client.post(f'/api/correction-requests/{identifier}/review',json={'approved':True,'reason':'Evidence reviewed.'}).status_code==200
    assert client.post(f'/api/correction-requests/{identifier}/review',json={'approved':False,'reason':'Again'}).status_code==409
    login(client,'S1')
    record=next(r for r in client.get('/api/me/attendance').json()['data'] if r['session']['session_id']==1)
    assert record['status']=='EXCUSED'

def test_csv_export_scopes_escapes_and_validates(client,database):
    assert client.get('/api/admin/export-attendance').status_code==403
    admin(client)
    with sqlite3.connect(database) as c:c.execute("UPDATE users SET full_name='=FORMULA' WHERE user_id=1")
    result=client.get('/api/admin/export-attendance?course_id=1&student_id=1&date_from=2026-09-22&date_to=2026-09-22')
    assert result.status_code==200
    assert "'=FORMULA" in result.text
    assert 'Other Student' not in result.text
    assert client.get('/api/admin/export-attendance?status=INVALID').status_code==422
    absent=client.get('/api/admin/export-attendance?course_id=1&status=ABSENT').text
    assert 'PRESENT' not in absent
    assert 'ABSENT' in absent
    assert client.get('/api/admin/export-attendance?date_from=2027-01-01&date_to=2026-01-01').status_code==422

def test_revoke_and_require_change(client):
    login(client,'S1');student_token=client.headers['Authorization']
    admin(client)
    assert client.post('/api/admin/security/1/revoke').status_code==200
    assert client.get('/api/auth/me',headers={'Authorization':student_token}).status_code==401
    assert client.post('/api/admin/security/1/require-password-change').status_code==200
    login(client,'S1')
    assert client.get('/api/auth/security').json()['must_change_password']
    assert client.get('/api/me/attendance').status_code==403

def test_late_enrollment_cannot_request_correction_for_frozen_past_session(client):
    assert client.post('/api/courses/1/enrollments',json={'university_id':'S8'}).status_code==200
    login(client,'S8')
    assert client.post('/api/correction-requests',json={'session_id':1,'requested_status':'PRESENT','reason':'Not in original roster'}).status_code==404


def test_management_features_require_administrator(client):
    for path in ['/api/admin/terms','/api/admin/security','/api/admin/device-health','/api/admin/export-attendance']:
        assert client.get(path).status_code==403
    assert client.post('/api/admin/terms',json={'name':'Spring','academic_year':2027}).status_code==403
    assert client.post('/api/admin/bulk-enrollment',json={'course_id':1,'university_ids':['S1']}).status_code==403


def test_device_health_distinguishes_stale_and_never_reported(client,database):
    with sqlite3.connect(database) as c:
        c.execute('CREATE TABLE beacons(beacon_id INTEGER PRIMARY KEY,classroom_id INTEGER,label TEXT,status TEXT)')
        c.execute('CREATE TABLE detection_logs(detection_id INTEGER PRIMARY KEY,beacon_id INTEGER,detected_at TEXT)')
        c.execute("INSERT INTO beacons VALUES(1,1,'Door','ACTIVE'),(2,2,'Lab','MAINTENANCE')")
        c.execute("INSERT INTO detection_logs VALUES(1,1,'2000-01-01T10:00:00+09:00')")
    admin(client)
    result=client.get('/api/admin/device-health').json()['data']
    assert [r['signal'] for r in result]==['STALE','NEVER_REPORTED']
