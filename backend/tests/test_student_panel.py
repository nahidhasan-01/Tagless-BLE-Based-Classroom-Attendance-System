from test_api import client,database,encoded_password,login_as

def test_student_panel_public_shell_and_csp(client):
    response=client.get('/student')
    assert response.status_code==200
    assert "script-src 'self'" in response.headers['content-security-policy']
    assert 'Student workspace' in response.text
    assert client.get('/api/me/courses').status_code==403
    assert client.get('/api/me/meetings').status_code==403
    assert client.get('/api/me/profile').status_code==403

def test_student_own_course_and_meeting_metadata_only(client):
    headers=login_as(client,'S1')
    courses=client.get('/api/me/courses',headers=headers).json()['data']
    assert [c['course_id'] for c in courses]==[1]
    assert courses[0]['professor_name']=='Professor'
    assert courses[0]['professor_university_id']=='P1'
    meetings=client.get('/api/me/meetings',headers=headers).json()['data']
    assert {m['course_id'] for m in meetings}=={1}
    assert meetings[0]['building_name']=='Building'
    assert 'opens_at' in meetings[0]['checkin']
    profile=client.get('/api/me/profile',headers=headers).json()['data']
    assert profile['university_id']=='S1' and profile['device_registered']
    assert 'device_hash' not in profile and 'password_hash' not in profile
    assert client.get('/api/courses/1/students',headers=headers).status_code==403
    assert client.get('/api/students/2/attendance-history',headers=headers).status_code==403
    assert client.get('/api/sessions/4/attendance',headers=headers).status_code==404
    assert client.post('/api/correction-requests',headers=headers,json={'session_id':4,'requested_status':'PRESENT','reason':'Another course'}).status_code==404
    assert client.get('/api/professor/export-attendance',headers=headers).status_code==403
    assert client.get('/api/admin/users',headers=headers).status_code==403

def test_personal_attendance_contains_own_decision_and_not_peers(client):
    assert client.put('/api/sessions/1/students/1/decision',json={'status':'ABSENT','reason':'Professor recorded this absence.'}).status_code==200
    result=client.get('/api/me/attendance',headers=login_as(client,'S1')).json()['data']
    assert {row['student_id'] for row in result}=={1}
    record=next(row for row in result if row['session']['session_id']==1)
    assert record['professor_marked_absent']
    assert record['decision']['reason']=='Professor recorded this absence.'
    assert record['decision']['recorded_by']=='Professor'
    assert 'Student Two' not in str(result)

def test_empty_student_workspace_and_extra_id_do_not_leak_data(client):
    headers=login_as(client,'S8')
    assert client.get('/api/me/courses?student_id=1',headers=headers).json()['data']==[]
    assert client.get('/api/me/meetings?student_id=1',headers=headers).json()['data']==[]
    assert client.get('/api/me/attendance?student_id=1',headers=headers).json()['data']==[]
    assert client.get('/api/me/profile?user_id=1',headers=headers).json()['data']['university_id']=='S8'
