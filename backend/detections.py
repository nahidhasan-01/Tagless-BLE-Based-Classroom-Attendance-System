"""ESP32 detection ingestion for the local hardware prototype."""
from datetime import datetime
import hmac
import os
import uuid
from typing import Literal

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, ConfigDict, Field, StrictInt, field_validator, model_validator

from attendance_clock import now_seoul,window_info
from governance import course_writable
from db import open_database


MAC_PATTERN = r'^(?:[0-9a-fA-F]{2}:){5}[0-9a-fA-F]{2}$'
TOKEN_PATTERN = r'^[A-Za-z0-9_-]{8,64}$'
MOBILE_TOKEN_PREFIX = '8f34c1a2'


def initialize_detection_tokens(target):
    with open_database(target, write=True) as c:
        c.execute('BEGIN IMMEDIATE')
        c.execute("""CREATE TABLE IF NOT EXISTS student_tokens (
            token TEXT PRIMARY KEY NOT NULL,
            student_id INTEGER NOT NULL REFERENCES users(user_id),
            is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1))
        )""")
        columns = {row['name'] for row in c.execute('PRAGMA table_info(detection_logs)')}
        if columns and 'observed_mac' not in columns:
            c.execute('ALTER TABLE detection_logs ADD COLUMN observed_mac TEXT')


class DetectionInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    beacon_id: StrictInt = Field(gt=0, le=9007199254740991)
    rssi: StrictInt = Field(ge=-127, le=0)
    tag_id: str | None = Field(default=None, pattern=MAC_PATTERN)
    student_token: str | None = Field(default=None, pattern=TOKEN_PATTERN)
    observed_mac: str | None = Field(default=None, pattern=MAC_PATTERN)
    movement: Literal['entry', 'exit'] | None = 'entry'

    @field_validator('movement', mode='before')
    @classmethod
    def normalize_movement(cls, value):
        return value.strip().lower() if isinstance(value, str) else value

    @model_validator(mode='after')
    def check_identity(self):
        if (self.tag_id is None) == (self.student_token is None):
            raise ValueError('Provide exactly one of tag_id and student_token.')
        return self


def create_detection_router(target, auth):
    router = APIRouter()

    @router.post('/api/me/attendance-token', tags=['Detections'])
    def provision_attendance_token(user=Depends(auth.current_user)):
        if user['role'] != 'STUDENT':
            raise HTTPException(403, 'Student account required.')
        with open_database(target, write=True) as c:
            c.execute('BEGIN IMMEDIATE')
            existing = c.execute(
                """SELECT token, is_active FROM student_tokens
                   WHERE student_id=? AND token GLOB ? AND length(token)=36
                   ORDER BY token LIMIT 1""",
                (user['user_id'], MOBILE_TOKEN_PREFIX + '-*'),
            ).fetchone()
            if existing:
                if not existing['is_active']:
                    raise HTTPException(403, 'Mobile attendance token is inactive.')
                token = existing['token']
            else:
                token = MOBILE_TOKEN_PREFIX + str(uuid.uuid4())[8:]
                c.execute('INSERT INTO student_tokens(token, student_id) VALUES (?, ?)',
                          (token, user['user_id']))
        return {'data': {'student_token': token}}

    @router.post('/api/detections', tags=['Detections'], status_code=201)
    def detect(body: DetectionInput, x_device_key: str = Header(default='')):
        movement = body.movement if 'movement' in body.model_fields_set else None
        expected_key = os.getenv(f'TAGLESS_DEVICE_KEY_{body.beacon_id}')
        if (body.student_token is not None or expected_key) and (
            not expected_key or not hmac.compare_digest(x_device_key.encode(), expected_key.encode())
        ):
            raise HTTPException(401, 'Invalid classroom device key.')
        legacy_tag = body.tag_id.lower() if body.tag_id else None
        with open_database(target, write=True) as c:
            c.execute('BEGIN IMMEDIATE')
            beacon = c.execute("SELECT * FROM beacons WHERE beacon_id=? AND status='ACTIVE'", (body.beacon_id,)).fetchone()
            if not beacon:
                raise HTTPException(404, 'Active beacon not found.')
            if body.student_token is not None:
                students = c.execute("""SELECT u.user_id FROM student_tokens t
                    JOIN users u ON u.user_id=t.student_id
                    WHERE t.token=? AND t.is_active=1 AND u.role='STUDENT' AND u.is_active=1""",
                    (body.student_token,)).fetchall()
            else:
                students = c.execute("SELECT user_id FROM users WHERE lower(device_hash)=? AND role='STUDENT' AND is_active=1", (legacy_tag,)).fetchall()
            if not students:
                detail = {'result': 'unknown_token'} if body.student_token else 'Tag is not registered to an active student.'
                raise HTTPException(404, detail)
            if len(students) != 1:
                raise HTTPException(409, 'Tag matches multiple students; correct the device mapping.')
            sessions = c.execute("SELECT * FROM class_sessions WHERE classroom_id=? AND status='ACTIVE'", (beacon['classroom_id'],)).fetchall()
            if len(sessions) != 1:
                raise HTTPException(409, 'The beacon classroom must have exactly one ACTIVE session.')
            session = sessions[0]
            course_writable(c,session['course_id'])
            uid, sid = students[0]['user_id'], session['session_id']
            if not c.execute("SELECT 1 FROM enrollments WHERE student_id=? AND course_id=? AND status='ACTIVE'", (uid, session['course_id'])).fetchone():
                raise HTTPException(403, 'Student is not actively enrolled in this course.')
            attendance = c.execute('SELECT * FROM attendance WHERE student_id=? AND session_id=?', (uid, sid)).fetchone()
            # A radio packet cannot reverse a professor's movement or correction.
            previous = c.execute("""SELECT event_type,source FROM attendance_movements
                WHERE student_id=? AND session_id=? ORDER BY movement_id DESC LIMIT 1""",
                (uid, sid)).fetchone()
            protected = bool((previous and previous['source'] == 'MANUAL')
                             or (attendance and (attendance['verification_method'] == 'MANUAL' or attendance['exit_time'])))
            entered = bool(attendance and attendance['entry_time'])
            outside = bool(previous and previous['event_type'] == 'TEMPORARY_EXIT')
            leaving = movement == 'exit'
            first_entry = not entered and not leaving
            now=now_seoul()
            timing=window_info(session,now)
            rejection = None
            if protected:
                rejection = 'Existing manual attendance or movement/final exit takes precedence.'
            elif (first_entry or movement is None) and timing['state'] != 'OPEN':
                rejection = 'Detection is outside the attendance check-in window.'
            rejected=bool(rejection)
            arrival_status='LATE' if now>datetime.fromisoformat(timing['late_at']) else 'PRESENT'
            timestamp = now.isoformat(timespec='seconds')
            detection = c.execute('''INSERT INTO detection_logs
                (student_id,session_id,beacon_id,rssi,detected_at,device_hash,observed_mac,validation_result,rejection_reason)
                VALUES (?,?,?,?,?,?,?,?,?)''',
                (uid, sid, body.beacon_id, body.rssi, timestamp, legacy_tag, body.observed_mac,
                 'REJECTED' if rejected else 'ACCEPTED',
                 rejection))
            did = detection.lastrowid
            event = None
            if not rejected and leaving:
                if entered and not outside:
                    if not previous:
                        c.execute("""INSERT INTO attendance_movements
                            (session_id,student_id,event_type,occurred_at,request_id,source)
                            VALUES (?,?,'FIRST_ENTRY',?,?,'BLE')""",
                            (sid, uid, attendance['entry_time'], f'ble-{uuid.uuid4()}'))
                    event = 'TEMPORARY_EXIT'
            elif not rejected:
                if attendance:
                    c.execute('''UPDATE attendance SET last_detection_id=?,
                        first_detection_id=COALESCE(first_detection_id,?),
                        entry_time=COALESCE(entry_time,?),
                        status=CASE WHEN entry_time IS NULL THEN ? ELSE status END
                        WHERE attendance_id=?''', (did, did, timestamp, arrival_status, attendance['attendance_id']))
                else:
                    c.execute('''INSERT INTO attendance
                        (student_id,session_id,status,entry_time,verification_method,first_detection_id,last_detection_id)
                        VALUES (?,?,?,?,'BLE',?,?)''', (uid, sid, arrival_status, timestamp, did, did))
                if first_entry:
                    event = 'FIRST_ENTRY'
                elif outside and movement == 'entry':
                    event = 'RE_ENTRY'
            if event:
                c.execute("""INSERT INTO attendance_movements
                    (session_id,student_id,event_type,occurred_at,request_id,source)
                    VALUES (?,?,?,?,?,'BLE')""", (sid, uid, event, timestamp, f'ble-{uuid.uuid4()}'))
            status = c.execute('SELECT status FROM attendance WHERE student_id=? AND session_id=?', (uid, sid)).fetchone()
            if protected:
                result = 'protected_attendance'
            elif rejected:
                result = 'outside_attendance_window'
            elif event == 'FIRST_ENTRY':
                result = 'attendance_recorded'
            elif event:
                result = 'movement_recorded'
            else:
                result = 'duplicate_detection'
            return {'data': {'detection_id': did, 'session_id': sid, 'student_id': uid,
                             'result': result,
                             'movement': event,
                             'validation_result': 'REJECTED' if rejected else 'ACCEPTED',
                             'attendance_status': status['status'] if status else None, 'checkin':timing,'rejection_reason':rejection}}

    return router
