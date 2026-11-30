"""Audited manual and BLE classroom movements."""
from datetime import datetime, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from db import open_database
from governance import course_writable
from permissions import authorize_session, staff_only


def initialize_movements(target):
    with open_database(target, write=True) as c:
        c.execute("BEGIN IMMEDIATE")
        columns = {row['name']: row for row in c.execute("PRAGMA table_info(attendance_movements)")}
        legacy = columns and columns['recorded_by']['notnull']
        if legacy:
            c.execute("ALTER TABLE attendance_movements RENAME TO attendance_movements_legacy")
        c.execute("""CREATE TABLE IF NOT EXISTS attendance_movements (
            movement_id INTEGER PRIMARY KEY,
            session_id INTEGER NOT NULL REFERENCES class_sessions(session_id),
            student_id INTEGER NOT NULL REFERENCES users(user_id),
            event_type TEXT NOT NULL CHECK(event_type IN ('FIRST_ENTRY','TEMPORARY_EXIT','RE_ENTRY','FINAL_EXIT')),
            occurred_at TEXT NOT NULL,
            recorded_by INTEGER REFERENCES users(user_id),
            request_id TEXT NOT NULL UNIQUE,
            source TEXT NOT NULL DEFAULT 'MANUAL',
            CHECK((source='MANUAL' AND recorded_by IS NOT NULL)
               OR (source='BLE' AND recorded_by IS NULL))
        )""")
        if legacy:
            c.execute("""INSERT INTO attendance_movements
                (movement_id,session_id,student_id,event_type,occurred_at,recorded_by,request_id,source)
                SELECT movement_id,session_id,student_id,event_type,occurred_at,recorded_by,request_id,source
                FROM attendance_movements_legacy""")
            c.execute("DROP TABLE attendance_movements_legacy")
        c.execute("CREATE INDEX IF NOT EXISTS movement_history ON attendance_movements(session_id,student_id,movement_id)")


def add_history(c, session, data):
    history = {}
    for event in c.execute("SELECT movement_id,student_id,event_type,occurred_at,source FROM attendance_movements WHERE session_id=? ORDER BY movement_id", (session['session_id'],)):
        history.setdefault(event['student_id'], []).append(dict(event))
    for row in data:
        events = history.get(row['student_id'], [])
        # Historic attendance is preserved as recorded; no invented movements.
        last = events[-1]['event_type'] if events else None
        row['movements'] = events
        row['movement_state'] = last or ('FINAL_EXIT' if row['exit_time'] else 'UNKNOWN' if row['entry_time'] else 'NOT_ENTERED')
        row['temporary_exit_time'] = events[-1]['occurred_at'] if last == 'TEMPORARY_EXIT' else None
        row['last_reentry_time'] = next((e['occurred_at'] for e in reversed(events) if e['event_type']=='RE_ENTRY'), None)
        row['final_exit_time'] = row['exit_time']
        row['movement_closed'] = session['status'] in ('COMPLETED','CANCELLED')


def finalize_movements(c, session_id):
    # The last unreversed departure is now known to have been the final exit.
    # Keep its observed time, not the later session-close time.
    for event in c.execute("""SELECT m.* FROM attendance_movements m
        WHERE m.session_id=? AND m.event_type='TEMPORARY_EXIT'
        AND m.movement_id=(SELECT MAX(x.movement_id) FROM attendance_movements x
            WHERE x.session_id=m.session_id AND x.student_id=m.student_id)""", (session_id,)).fetchall():
        c.execute("UPDATE attendance_movements SET event_type='FINAL_EXIT' WHERE movement_id=?", (event['movement_id'],))
        c.execute("UPDATE attendance SET exit_time=? WHERE session_id=? AND student_id=?", (event['occurred_at'],session_id,event['student_id']))


class MovementInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    action: Literal['ENTRY','EXIT']
    request_id: str = Field(min_length=16,max_length=100,pattern=r'^[A-Za-z0-9_-]+$')


def create_movement_router(target, auth):
    from sessions import get_session, session_number
    router = APIRouter()

    @router.post('/api/sessions/{session_id}/students/{student_id}/movements', tags=['Attendance'])
    def record(session_id: str, student_id: str, body: MovementInput, user=Depends(auth.current_user)):
        staff_only(user)
        sid, uid = session_number(session_id), session_number(student_id)
        with open_database(target, write=True) as c:
            c.execute('BEGIN IMMEDIATE')
            session = get_session(c, sid)
            authorize_session(c, session, user)
            course_writable(c,session["course_id"])
            previous = c.execute('SELECT * FROM attendance_movements WHERE request_id=?',(body.request_id,)).fetchone()
            if previous:
                action = 'ENTRY' if previous['event_type'] in ('FIRST_ENTRY','RE_ENTRY') else 'EXIT'
                if (previous['session_id'],previous['student_id'],previous['recorded_by'],action)!=(sid,uid,user['user_id'],body.action):
                    raise HTTPException(409,'This request ID belongs to another movement.')
                return {'data':dict(previous)}
            if session['status']!='ACTIVE':
                raise HTTPException(409,'Movements can only be recorded during an active session.')
            if not c.execute("SELECT 1 FROM enrollments e JOIN users u ON u.user_id=e.student_id WHERE e.course_id=? AND e.student_id=? AND e.status='ACTIVE' AND u.role='STUDENT' AND u.is_active=1",(session['course_id'],uid)).fetchone():
                raise HTTPException(404,'Active enrolled student not found.')
            last = c.execute('SELECT * FROM attendance_movements WHERE session_id=? AND student_id=? ORDER BY movement_id DESC LIMIT 1',(sid,uid)).fetchone()
            attendance = c.execute('SELECT * FROM attendance WHERE session_id=? AND student_id=?',(sid,uid)).fetchone()
            if attendance and attendance['exit_time']:
                raise HTTPException(409,'A final exit is already recorded.')
            inside = (last and last['event_type'] in ('FIRST_ENTRY','RE_ENTRY')) or (not last and attendance and attendance['entry_time'])
            if body.action=='ENTRY' and inside:
                raise HTTPException(409,'The student is already inside; record an exit before re-entry.')
            if body.action=='EXIT' and not inside:
                raise HTTPException(409,'An exit requires a preceding entry.')
            now = datetime.now().astimezone()
            timestamp = now.isoformat(timespec='seconds')
            kind = 'TEMPORARY_EXIT' if body.action=='EXIT' else 'RE_ENTRY' if last else 'FIRST_ENTRY'
            if kind=='FIRST_ENTRY':
                planned = datetime.fromisoformat(session['session_date']+'T'+session['start_time']).replace(tzinfo=now.tzinfo)
                status = 'LATE' if now>planned+timedelta(minutes=session['late_after_minutes']) else 'PRESENT'
                if attendance:
                    c.execute("UPDATE attendance SET entry_time=?,status=?,verification_method='MANUAL' WHERE attendance_id=?",(timestamp,status,attendance['attendance_id']))
                else:
                    c.execute("INSERT INTO attendance(student_id,session_id,status,entry_time,verification_method) VALUES (?,?,?,?,'MANUAL')",(uid,sid,status,timestamp))
            cursor = c.execute('INSERT INTO attendance_movements(session_id,student_id,event_type,occurred_at,recorded_by,request_id) VALUES (?,?,?,?,?,?)',(sid,uid,kind,timestamp,user['user_id'],body.request_id))
            return {'data':dict(c.execute('SELECT * FROM attendance_movements WHERE movement_id=?',(cursor.lastrowid,)).fetchone())}
    return router
