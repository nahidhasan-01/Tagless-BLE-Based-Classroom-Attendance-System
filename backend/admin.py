"""Administrator management API. Changes are transactional and audited."""
import json
import sqlite3
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator
from governance import course_writable
from auth import hash_password
from db import open_database, rows

class Input(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)

class Account(Input):
    university_id: str = Field(min_length=1, max_length=64, pattern=r'^[A-Za-z0-9_-]+$')
    full_name: str = Field(min_length=1, max_length=150)
    role: Literal['ADMIN', 'PROFESSOR', 'STUDENT']
    is_active: bool = True
    device_hash: str | None = Field(default=None, max_length=128)
    password: SecretStr | None = Field(default=None, min_length=12, max_length=128)

class Course(Input):
    course_code: str = Field(min_length=1, max_length=40)
    course_name: str = Field(min_length=1, max_length=150)
    professor_id: int = Field(gt=0)
    semester: str = Field(min_length=1, max_length=40)
    academic_year: int = Field(ge=2000, le=2200)

class Room(Input):
    building_name: str = Field(min_length=1, max_length=100)
    room_number: str = Field(min_length=1, max_length=40)
    floor: str | None = Field(default=None, max_length=20)
    wifi_bssid: str | None = Field(default=None, max_length=128)

class Beacon(Input):
    classroom_id: int = Field(gt=0)
    beacon_uuid: str = Field(min_length=1, max_length=128)
    label: str = Field(min_length=1, max_length=100)
    major_id: int | None = Field(default=None, ge=0, le=65535)
    minor_id: int | None = Field(default=None, ge=0, le=65535)
    tx_power: int | None = Field(default=None, ge=-127, le=20)
    status: Literal['ACTIVE', 'INACTIVE', 'MAINTENANCE'] = 'ACTIVE'

def initialize_admin(path):
    with open_database(path, write=True) as c:
        c.execute('''CREATE TABLE IF NOT EXISTS admin_audit (
            audit_id INTEGER PRIMARY KEY, actor_id INTEGER NOT NULL REFERENCES users(user_id),
            action TEXT NOT NULL, resource TEXT NOT NULL, resource_id INTEGER NOT NULL,
            changes TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)''')

def audit_admin_change(connection, user, action, resource, identifier, changes):
    if user['role'] == 'ADMIN':
        connection.execute('INSERT INTO admin_audit(actor_id,action,resource,resource_id,changes) VALUES(?,?,?,?,?)',
            (user['user_id'], action, resource, identifier, json.dumps(changes)))

def create_admin_router(path, auth):
    router = APIRouter(prefix='/api/admin', tags=['Administration'])
    def administrator(user=Depends(auth.current_user)):
        if user['role'] != 'ADMIN':
            raise HTTPException(403, 'Administrator access required.')
        return user

    @router.get('/overview')
    def overview(user=Depends(administrator)):
        with open_database(path) as c:
            result = {name: c.execute('SELECT COUNT(*) FROM '+name).fetchone()[0]
                      for name in ('users','courses','classrooms','beacons','class_sessions')}
            result['active_students'] = c.execute("SELECT COUNT(*) FROM users WHERE role='STUDENT' AND is_active=1").fetchone()[0]
            result['active_professors'] = c.execute("SELECT COUNT(*) FROM users WHERE role='PROFESSOR' AND is_active=1").fetchone()[0]
            result['active_sessions'] = c.execute("SELECT COUNT(*) FROM class_sessions WHERE status='ACTIVE'").fetchone()[0]
            return {'data': result}

    @router.get('/users/{identifier}/courses')
    def account_courses(identifier: int, user=Depends(administrator)):
        with open_database(path) as c:
            account=c.execute('SELECT user_id,university_id,full_name,role,is_active FROM users WHERE user_id=?',(identifier,)).fetchone()
            if account is None: raise HTTPException(404,'Account not found.')
            if account['role']=='STUDENT':
                courses=rows(c.execute("""SELECT c.*,u.full_name AS professor_name,u.university_id AS professor_university_id,
                    e.status AS enrollment_status FROM courses c JOIN enrollments e ON e.course_id=c.course_id
                    JOIN users u ON u.user_id=c.professor_id WHERE e.student_id=? ORDER BY c.course_code""",(identifier,)))
            elif account['role']=='PROFESSOR':
                courses=rows(c.execute("""SELECT c.*,u.full_name AS professor_name,u.university_id AS professor_university_id,
                    'ASSIGNED' AS enrollment_status FROM courses c JOIN users u ON u.user_id=c.professor_id
                    WHERE c.professor_id=? ORDER BY c.course_code""",(identifier,)))
            else: courses=[]
            return {'account':dict(account),'data':courses,'course_count':sum(x['enrollment_status']!='DROPPED' for x in courses)}

    @router.get('/audit')
    def audit(limit: int = 100, user=Depends(administrator)):
        if not 1 <= limit <= 500:
            raise HTTPException(422, 'Limit must be between 1 and 500.')
        with open_database(path) as c:
            return {'data': rows(c.execute('''SELECT a.*, u.full_name AS actor_name FROM admin_audit a
                JOIN users u ON u.user_id=a.actor_id ORDER BY audit_id DESC LIMIT ?''', (limit,)))}

    definitions = {
        'users': (Account, 'user_id', 'user_id, university_id, full_name, role, is_active, device_hash'),
        'courses': (Course, 'course_id', '*'),
        'classrooms': (Room, 'classroom_id', '*'),
        'beacons': (Beacon, 'beacon_id', '*'),
    }
    def save(resource, identifier, body, user):
        model, key, projection = definitions[resource]
        values = body.model_dump(exclude={'password'})
        encoded = hash_password(body.password.get_secret_value()) if resource == 'users' and body.password else None
        try:
            with open_database(path, write=True) as c:
                c.execute('BEGIN IMMEDIATE')
                old = c.execute(f'SELECT * FROM {resource} WHERE {key}=?', (identifier,)).fetchone() if identifier else None
                if identifier and old is None:
                    raise HTTPException(404, 'Record not found.')
                if resource == 'users':
                    if not identifier and not encoded:
                        raise HTTPException(422, 'A password is required for a new account.')
                    if old:
                        if old['role'] == 'ADMIN' and old['is_active'] and (values['role'] != 'ADMIN' or not values['is_active']):
                            if c.execute("SELECT COUNT(*) FROM users WHERE role='ADMIN' AND is_active=1").fetchone()[0] <= 1:
                                raise HTTPException(409, 'The last active administrator must remain active.')
                        if values['role'] != old['role']:
                            linked = c.execute('SELECT 1 FROM courses WHERE professor_id=?', (identifier,)).fetchone() or c.execute('SELECT 1 FROM enrollments WHERE student_id=?', (identifier,)).fetchone() or c.execute('SELECT 1 FROM attendance WHERE student_id=?', (identifier,)).fetchone()
                            if linked:
                                raise HTTPException(409, 'This account has course or attendance history. Keep its role and create a separate account.')
                        if old['role'] == 'PROFESSOR' and not values['is_active'] and c.execute('SELECT 1 FROM courses WHERE professor_id=?', (identifier,)).fetchone():
                            raise HTTPException(409, 'Reassign this professor’s courses before deactivating the account.')
                    if values['device_hash']:
                        values['device_hash'] = values['device_hash'].lower()
                        if values['role'] != 'STUDENT':
                            raise HTTPException(422, 'Device tags may only be assigned to students.')
                        if c.execute('SELECT 1 FROM users WHERE lower(device_hash)=? AND user_id!=?', (values['device_hash'], identifier or -1)).fetchone():
                            raise HTTPException(409, 'This device tag is already assigned.')
                    if c.execute('SELECT 1 FROM users WHERE university_id=? AND user_id!=?', (values['university_id'], identifier or -1)).fetchone():
                        raise HTTPException(409, 'University ID already exists.')
                    if encoded:
                        values['password_hash'] = encoded
                if resource == 'courses':
                    if old:
                        course_writable(c, identifier)
                        if (old['semester']!=values['semester'] or old['academic_year']!=values['academic_year']) and c.execute('SELECT 1 FROM class_sessions WHERE course_id=?',(identifier,)).fetchone():
                            raise HTTPException(409,'Courses with meetings must retain their semester. Create a new course offering for another semester.')
                    if c.execute('SELECT 1 FROM academic_terms WHERE name=? AND academic_year=? AND archived=1',(values['semester'],values['academic_year'])).fetchone():
                        raise HTTPException(409,'The selected semester is archived.')
                    c.execute('INSERT OR IGNORE INTO academic_terms(name,academic_year) VALUES(?,?)',(values['semester'],values['academic_year']))
                    if not c.execute("SELECT 1 FROM users WHERE user_id=? AND role='PROFESSOR' AND is_active=1", (values['professor_id'],)).fetchone():
                        raise HTTPException(422, 'Choose an active professor.')
                    if old and old['professor_id'] != values['professor_id']:
                        if c.execute("SELECT 1 FROM class_sessions WHERE course_id=? AND status='ACTIVE'", (identifier,)).fetchone():
                            raise HTTPException(409, 'Close active class sessions before reassigning the professor.')
                if resource == 'beacons':
                    if not c.execute('SELECT 1 FROM classrooms WHERE classroom_id=?', (values['classroom_id'],)).fetchone():
                        raise HTTPException(422, 'Classroom not found.')
                if identifier:
                    c.execute(f'UPDATE {resource} SET '+', '.join(f'{k}=?' for k in values)+f' WHERE {key}=?', (*values.values(), identifier))
                else:
                    identifier = c.execute(f'INSERT INTO {resource} ('+', '.join(values)+') VALUES ('+', '.join('?' for _ in values)+')', tuple(values.values())).lastrowid
                if resource == 'users' and encoded:
                    c.execute('INSERT INTO account_security(user_id,must_change_password) VALUES(?,1) ON CONFLICT(user_id) DO UPDATE SET must_change_password=1',(identifier,))
                if resource == 'users' and old:
                    security_changed = encoded or any(old[k] != values[k] for k in ('role','is_active','university_id'))
                    if security_changed:
                        c.execute('DELETE FROM auth_sessions WHERE user_id=?', (identifier,))
                    c.execute('UPDATE users SET updated_at=CURRENT_TIMESTAMP WHERE user_id=?', (identifier,))
                safe = {k:v for k,v in values.items() if k not in ('password_hash','device_hash','wifi_bssid')}
                if encoded: safe['password_changed'] = True
                c.execute('INSERT INTO admin_audit(actor_id,action,resource,resource_id,changes) VALUES(?,?,?,?,?)',
                    (user['user_id'], 'UPDATE' if old else 'CREATE', resource, identifier, json.dumps(safe)))
                return {'data': dict(c.execute(f'SELECT {projection} FROM {resource} WHERE {key}=?', (identifier,)).fetchone())}
        except sqlite3.IntegrityError:
            raise HTTPException(409, 'A unique value is already in use or a related record is invalid.')

    def register(resource, model, key, projection):
        def listing(user=Depends(administrator)):
            with open_database(path) as c:
                return {'data': rows(c.execute(f'SELECT {projection} FROM {resource} ORDER BY {key} DESC'))}
        def creating(body, user=Depends(administrator)):
            return save(resource, None, body, user)
        def updating(identifier: int, body, user=Depends(administrator)):
            if identifier < 1: raise HTTPException(422, 'Invalid record ID.')
            return save(resource, identifier, body, user)
        creating.__annotations__['body'] = model
        updating.__annotations__['body'] = model
        router.add_api_route('/'+resource, listing, methods=['GET'])
        router.add_api_route('/'+resource, creating, methods=['POST'], status_code=201)
        router.add_api_route('/'+resource+'/{identifier}', updating, methods=['PUT'])
    for resource, (model, key, projection) in definitions.items():
        register(resource, model, key, projection)
    return router
