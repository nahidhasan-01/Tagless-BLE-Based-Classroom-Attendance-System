"""Class-session scheduling and explicit lifecycle transitions."""
from datetime import date, time
import re
import sqlite3

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, StrictInt, field_validator, model_validator

from governance import course_writable, snapshot_session
from db import open_database, rows
from admin import audit_admin_change
from movements import finalize_movements
from permissions import authorize_session, owned_course, staff_only

class SessionCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", json_schema_extra={"example": {
        "course_id": 1, "classroom_id": 1, "session_date": "2026-09-25",
        "start_time": "10:00", "end_time": "11:30", "late_after_minutes": 10,
        "attendance_window_before_minutes": 10, "attendance_window_after_minutes": 20,
    }})
    course_id: StrictInt = Field(gt=0, le=9007199254740991)
    classroom_id: StrictInt = Field(gt=0, le=9007199254740991)
    session_date: str = Field(pattern=r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$", description="Planned local date, YYYY-MM-DD.")
    start_time: str = Field(pattern=r"^(?:[01][0-9]|2[0-3]):[0-5][0-9](:[0-5][0-9])?$", description="Local time, HH:MM or HH:MM:SS.")
    end_time: str = Field(pattern=r"^(?:[01][0-9]|2[0-3]):[0-5][0-9](:[0-5][0-9])?$")
    late_after_minutes: StrictInt = Field(default=10, ge=0, le=1440)
    attendance_window_before_minutes: StrictInt = Field(default=10, ge=0, le=240)
    attendance_window_after_minutes: StrictInt = Field(default=20, ge=0, le=240)

    @field_validator("session_date")
    @classmethod
    def valid_date(cls, value):
        return date.fromisoformat(value).isoformat()

    @field_validator("start_time", "end_time")
    @classmethod
    def valid_time(cls, value):
        return time.fromisoformat(value).isoformat(timespec="seconds")

    @model_validator(mode="after")
    def valid_interval(self):
        if self.end_time <= self.start_time:
            raise ValueError("End time must be after start time on the same day.")
        def seconds(value):
            parsed = time.fromisoformat(value)
            return parsed.hour * 3600 + parsed.minute * 60 + parsed.second
        if self.late_after_minutes * 60 > seconds(self.end_time) - seconds(self.start_time):
            raise ValueError("Late threshold cannot exceed the session duration.")
        return self

def session_number(value):
    if not re.fullmatch(r"[1-9][0-9]{0,15}", value) or int(value) > 9007199254740991:
        raise HTTPException(400, "Session ID must be a positive integer.")
    return int(value)

def get_session(connection, identifier):
    record = connection.execute("""
        SELECT cs.*, c.professor_id FROM class_sessions cs
        JOIN courses c ON c.course_id = cs.course_id WHERE cs.session_id = ?
    """, (identifier,)).fetchone()
    if record is None:
        raise HTTPException(404, "Session not found.")
    return dict(record)

def public_session(record):
    return {key: value for key, value in record.items() if key != "professor_id"}

def change_state(target, identifier, action, user):
    staff_only(user)
    with open_database(target, write=True) as connection:
        connection.execute("BEGIN IMMEDIATE")
        session = get_session(connection, session_number(identifier))
        authorize_session(connection, session, user)
        course_writable(connection, session["course_id"])
        required, destination = {
            "start": ("SCHEDULED", "ACTIVE"),
            "close": ("ACTIVE", "COMPLETED"),
            "cancel": ("SCHEDULED", "CANCELLED"),
        }[action]
        if session["status"] == destination:
            return {"data": public_session(session)}
        if session["status"] != required:
            raise HTTPException(409, {"start": "Only scheduled sessions can be started.",
                                  "close": "Only active sessions can be closed.",
                                  "cancel": "Only scheduled sessions can be cancelled."}[action])
        if action == "start":
            conflict = connection.execute("""
                SELECT 1 FROM class_sessions cs JOIN courses c ON c.course_id = cs.course_id
                WHERE cs.status = 'ACTIVE' AND cs.session_id != ?
                  AND (cs.course_id = ? OR cs.classroom_id = ? OR c.professor_id = ?)
                LIMIT 1
            """, (session["session_id"], session["course_id"], session["classroom_id"], session["professor_id"])).fetchone()
            if conflict:
                raise HTTPException(409, "Another session is already active for this course, classroom or professor. Close it first.")
        if action == "cancel" and connection.execute(
            "SELECT 1 FROM attendance WHERE session_id = ? LIMIT 1", (session["session_id"],)
        ).fetchone():
            raise HTTPException(409, "A session with attendance records cannot be cancelled.")
        if action == "close":
            snapshot_session(connection, session["session_id"])
            finalize_movements(connection, session["session_id"])
        connection.execute("UPDATE class_sessions SET status = ? WHERE session_id = ?",
                           (destination, session["session_id"]))
        audit_admin_change(connection, user, action.upper(), 'class_sessions', session['session_id'], {'status': destination})
        session["status"] = destination
        return {"data": public_session(session)}

def create_session_router(target, auth):
    router = APIRouter()

    @router.get("/api/classrooms", tags=["Classrooms"])
    def classrooms(user=Depends(auth.current_user)):
        staff_only(user)
        with open_database(target) as connection:
            return {"data": rows(connection.execute("""
                SELECT classroom_id, building_name, room_number, floor
                FROM classrooms ORDER BY building_name, room_number
            """))}

    @router.post("/api/sessions", tags=["Sessions"], status_code=201)
    def create_session(body: SessionCreate, user=Depends(auth.current_user)):
        staff_only(user)
        try:
            with open_database(target, write=True) as connection:
                connection.execute("BEGIN IMMEDIATE")
                course = owned_course(connection, body.course_id, user)
                course_writable(connection, body.course_id)
                if not connection.execute("SELECT 1 FROM classrooms WHERE classroom_id = ?", (body.classroom_id,)).fetchone():
                    raise HTTPException(404, "Classroom not found.")
                duplicate = connection.execute("""
                    SELECT 1 FROM class_sessions WHERE course_id = ? AND session_date = ?
                    AND time(start_time) = time(?)
                """, (body.course_id, body.session_date, body.start_time)).fetchone()
                if duplicate:
                    raise HTTPException(409, "A session already exists for this course, date and start time.")
                conflict = connection.execute("""
                    SELECT 1 FROM class_sessions cs JOIN courses c ON c.course_id = cs.course_id
                    WHERE cs.session_date = ? AND cs.status IN ('SCHEDULED', 'ACTIVE')
                      AND (cs.course_id = ? OR cs.classroom_id = ? OR c.professor_id = ?)
                      AND time(cs.start_time) < time(?) AND time(cs.end_time) > time(?)
                    LIMIT 1
                """, (body.session_date, body.course_id, body.classroom_id, course["professor_id"],
                      body.end_time, body.start_time)).fetchone()
                if conflict:
                    raise HTTPException(409, "This schedule overlaps another session for the course, classroom or professor.")
                values = body.model_dump()
                columns = tuple(values)
                cursor = connection.execute(
                    "INSERT INTO class_sessions (" + ", ".join(columns) + ", status) VALUES (" +
                    ", ".join("?" for _ in columns) + ", 'SCHEDULED')",
                    tuple(values[key] for key in columns),
                )
                created = get_session(connection, cursor.lastrowid)
                audit_admin_change(connection, user, 'CREATE', 'class_sessions', cursor.lastrowid, values)
        except sqlite3.IntegrityError:
            raise HTTPException(409, "The session conflicts with an existing database record.") from None
        return {"data": public_session(created)}

    @router.get("/api/sessions/{session_id}", tags=["Sessions"])
    def session_detail(session_id: str, user=Depends(auth.current_user)):
        with open_database(target) as connection:
            session = get_session(connection, session_number(session_id))
            authorize_session(connection, session, user)
        return {"data": public_session(session)}

    @router.post("/api/sessions/{session_id}/start", tags=["Sessions"])
    def start(session_id: str, user=Depends(auth.current_user)):
        return change_state(target, session_id, "start", user)

    @router.post("/api/sessions/{session_id}/close", tags=["Sessions"])
    def close(session_id: str, user=Depends(auth.current_user)):
        return change_state(target, session_id, "close", user)

    @router.post("/api/sessions/{session_id}/cancel", tags=["Sessions"])
    def cancel(session_id: str, user=Depends(auth.current_user)):
        return change_state(target, session_id, "cancel", user)

    return router
