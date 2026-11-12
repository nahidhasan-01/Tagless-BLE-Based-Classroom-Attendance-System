"""ESP32 detection ingestion for the local hardware prototype."""
from datetime import datetime, timezone, timedelta

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field, StrictInt, field_validator

from attendance_clock import now_seoul,window_info
from governance import course_writable
from db import open_database


class DetectionInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    beacon_id: StrictInt = Field(gt=0, le=9007199254740991)
    rssi: StrictInt = Field(ge=-127, le=0)
    tag_id: str = Field(pattern=r'^(?:[0-9a-fA-F]{2}:){5}[0-9a-fA-F]{2}$')

    @field_validator('tag_id')
    @classmethod
    def normalize_tag(cls, value):
        return value.lower()


def create_detection_router(target):
    router = APIRouter()

    @router.post('/api/detections', tags=['Detections'], status_code=201)
    def detect(body: DetectionInput):
        with open_database(target, write=True) as c:
            c.execute('BEGIN IMMEDIATE')
            beacon = c.execute("SELECT * FROM beacons WHERE beacon_id=? AND status='ACTIVE'", (body.beacon_id,)).fetchone()
            if not beacon:
                raise HTTPException(404, 'Active beacon not found.')
            students = c.execute("SELECT user_id FROM users WHERE lower(device_hash)=? AND role='STUDENT' AND is_active=1", (body.tag_id,)).fetchall()
            if not students:
                raise HTTPException(404, 'Tag is not registered to an active student.')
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
            movement = c.execute('SELECT 1 FROM attendance_movements WHERE student_id=? AND session_id=? LIMIT 1', (uid, sid)).fetchone()
            protected = bool(movement or (attendance and (attendance['verification_method'] == 'MANUAL' or attendance['exit_time'])))
            now=now_seoul()
            timing=window_info(session,now)
            rejection='Existing manual attendance or movement/final exit takes precedence.' if protected else 'Detection is outside the attendance check-in window.' if timing['state']!='OPEN' else None
            rejected=bool(rejection)
            arrival_status='LATE' if now>datetime.fromisoformat(timing['late_at']) else 'PRESENT'
            timestamp = now.isoformat(timespec='seconds')
            detection = c.execute('''INSERT INTO detection_logs
                (student_id,session_id,beacon_id,rssi,detected_at,device_hash,validation_result,rejection_reason)
                VALUES (?,?,?,?,?,?,?,?)''',
                (uid, sid, body.beacon_id, body.rssi, timestamp, body.tag_id,
                 'REJECTED' if rejected else 'ACCEPTED',
                 rejection))
            did = detection.lastrowid
            if not rejected:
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
            status = c.execute('SELECT status FROM attendance WHERE student_id=? AND session_id=?', (uid, sid)).fetchone()
            return {'data': {'detection_id': did, 'session_id': sid, 'student_id': uid,
                             'validation_result': 'REJECTED' if rejected else 'ACCEPTED',
                             'attendance_status': status['status'] if status else None, 'checkin':timing,'rejection_reason':rejection}}

    return router
