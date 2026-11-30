"""Authenticated attendance reporting and course enrollment APIs."""
import logging
from pathlib import Path
import re
from contextlib import asynccontextmanager
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, Form, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, SecretStr
from starlette.exceptions import HTTPException as StarletteHTTPException

from attendance_clock import window_info
from admin import create_admin_router, initialize_admin, audit_admin_change
from decisions import initialize_decisions, create_decision_router, enrich_history
from governance import initialize_governance, preserve_history, course_writable
from operations import create_operations_router
from auth import AuthService, public_user
from sessions import create_session_router
from detections import create_detection_router, initialize_detection_tokens
from movements import add_history, initialize_movements, create_movement_router
from db import database_path, open_database, rows, validate_schema
from permissions import authorize_session, course_scope, owned_course, session_scope, staff_only

MAX_SAFE_INTEGER = 9007199254740991

def positive_integer(value, name, maximum=MAX_SAFE_INTEGER):
    if not re.fullmatch(r"[1-9][0-9]*", value) or len(value) > 16:
        raise HTTPException(400, f"{name} must be a positive integer.")
    result = int(value)
    if result > maximum:
        raise HTTPException(400, f"{name} must be a positive integer up to {maximum}.")
    return result


def session_report(connection, raw_id, user):
    session_id = positive_integer(raw_id, "session ID")
    record = connection.execute("""
        SELECT cs.session_id, cs.course_id, c.course_code, c.course_name, c.professor_id,
               cs.session_date, cs.start_time, cs.end_time, cs.status, cs.late_after_minutes,
               cs.attendance_window_before_minutes, cs.attendance_window_after_minutes
        FROM class_sessions cs JOIN courses c ON c.course_id = cs.course_id
        WHERE cs.session_id = ?
    """, (session_id,)).fetchone()
    if record is None:
        raise HTTPException(404, "Session not found.")
    session = dict(record)
    authorize_session(connection, session, user)
    session.pop("professor_id")
    session["checkin"]=window_info(session)
    data = rows(connection.execute("""
        WITH roster AS (
            SELECT e.student_id FROM enrollments e WHERE e.course_id = ? AND e.status = 'ACTIVE'
                AND NOT EXISTS(SELECT 1 FROM session_roster_snapshots WHERE session_id=? )
            UNION SELECT student_id FROM session_roster_members WHERE session_id=?
            UNION SELECT student_id FROM attendance WHERE session_id = ?
        )
        SELECT u.user_id AS student_id, u.university_id, u.full_name, a.attendance_id,
            COALESCE(a.status, CASE WHEN ? = 'COMPLETED' THEN 'ABSENT'
                WHEN ? = 'CANCELLED' THEN 'NOT_APPLICABLE' ELSE 'PENDING' END) AS status,
            a.entry_time, a.exit_time, a.verification_method,
            CASE WHEN a.attendance_id IS NULL THEN 1 ELSE 0 END AS inferred
        FROM roster r JOIN users u ON u.user_id = r.student_id
        LEFT JOIN attendance a ON a.student_id = r.student_id AND a.session_id = ?
        WHERE (? IS NULL OR u.user_id = ?)
        ORDER BY u.university_id, u.user_id
    """, (session["course_id"], session_id, session_id, session_id, session["status"], session["status"], session_id,
          user["user_id"] if user["role"] == "STUDENT" else None,
          user["user_id"] if user["role"] == "STUDENT" else None)))
    for row in data:
        row["inferred"] = bool(row["inferred"])
    add_history(connection, session, data)
    return {"session": session, "data": data}


class PasswordChange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    current_password: SecretStr = Field(min_length=1, max_length=128)
    new_password: SecretStr = Field(min_length=12, max_length=128)

class EnrollmentInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    university_id: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")

class EnrollmentStatus(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: Literal["ACTIVE", "DROPPED"]

def list_sessions(connection, user):
    condition, parameters = session_scope(user)
    return rows(connection.execute("""
        SELECT cs.session_id, cs.course_id, c.course_code, c.course_name,
            cs.classroom_id, cs.session_date, cs.start_time, cs.end_time, cs.status,
            cs.late_after_minutes,cs.attendance_window_before_minutes,cs.attendance_window_after_minutes
        FROM class_sessions cs JOIN courses c ON c.course_id = cs.course_id
        WHERE """ + condition + """
        ORDER BY cs.session_date DESC, cs.start_time DESC, cs.session_id DESC
    """, parameters))

def create_app(path=None):
    target = database_path(path)
    auth = AuthService(target)

    @asynccontextmanager
    async def lifespan(app):
        with open_database(target) as connection:
            validate_schema(connection)
        initialize_movements(target)
        initialize_admin(target)
        initialize_decisions(target)
        initialize_governance(target)
        initialize_detection_tokens(target)
        yield

    app = FastAPI(title="Tagless Attendance API",
                  description="Sign in with your university ID. Students see their own attendance; professors manage their courses.",
                  version="3.2.0", lifespan=lifespan)
    app.state.auth = auth
    frontend = Path(__file__).resolve().parent.parent / "frontend"
    app.mount("/assets", StaticFiles(directory=frontend / "assets"), name="assets")

    @app.middleware("http")
    async def response_headers(request, call_next):
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        if request.url.path in ("/", "/admin", "/corrections", "/student") or request.url.path.startswith("/assets/"):
            response.headers["Content-Security-Policy"] = "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
            response.headers["Referrer-Policy"] = "same-origin"

        return response

    @app.exception_handler(StarletteHTTPException)
    async def http_error(request, error):
        message = "Endpoint not found." if error.status_code == 404 and error.detail == "Not Found" else error.detail
        return JSONResponse({"error": message}, status_code=error.status_code, headers=error.headers)

    @app.exception_handler(RequestValidationError)
    async def validation_error(request, error):
        # Never echo input values: a malformed login or password change may contain secrets.
        details = [{"loc": item["loc"], "msg": item["msg"], "type": item["type"]} for item in error.errors()]
        return JSONResponse({"error": "Invalid request.", "details": details}, status_code=422)

    @app.exception_handler(Exception)
    async def internal_error(request, error):
        logging.getLogger(__name__).error("Request failed", exc_info=error)
        return JSONResponse({"error": "An internal server error occurred."}, status_code=500)

    @app.get("/", include_in_schema=False)
    def home():
        return FileResponse(frontend / "index.html", media_type="text/html")

    @app.get('/corrections', include_in_schema=False)
    def corrections_home():
        return FileResponse(frontend / 'corrections.html', media_type='text/html')

    @app.get('/student', include_in_schema=False)
    def student_home():
        return FileResponse(frontend / 'student.html', media_type='text/html')

    @app.get("/admin", include_in_schema=False)
    def admin_home():
        return FileResponse(frontend / "admin.html", media_type="text/html")

    @app.get("/api/health", tags=["Health"])
    def health():
        with open_database(target) as connection:
            connection.execute("SELECT 1").fetchone()
        return {"status": "ok", "database": "connected", "mode": "authenticated"}

    @app.post("/api/auth/login", tags=["Authentication"])
    def login(request: Request,
              username: Annotated[str, Form(min_length=1, max_length=64)],
              password: Annotated[str, Form(min_length=1, max_length=128)]):
        return auth.login(username, password, request.client.host if request.client else "local")

    @app.get("/api/auth/me", tags=["Authentication"])
    def me(user=Depends(auth.current_user)):
        return {"data": public_user(user)}

    @app.get('/api/auth/security', tags=['Authentication'])
    def password_requirement(user=Depends(auth.current_user)):
        with open_database(target) as c:
            item=c.execute('SELECT must_change_password FROM account_security WHERE user_id=?',(user['user_id'],)).fetchone()
            return {'must_change_password':bool(item and item[0])}

    @app.post("/api/auth/logout", tags=["Authentication"])
    def logout(user=Depends(auth.current_user)):
        auth.logout(user)
        return {"message": "Logged out."}

    @app.post("/api/auth/change-password", tags=["Authentication"])
    def change_password(body: PasswordChange, request: Request, user=Depends(auth.current_user)):
        auth.change_password(user, body.current_password.get_secret_value(), body.new_password.get_secret_value(),
                             request.client.host if request.client else "local")
        return {"message": "Password changed. All sessions were revoked; please sign in again."}

    @app.get("/api/students", tags=["Students"])
    def students(request: Request, page: str = "1", limit: str = "50", user=Depends(auth.current_user)):
        staff_only(user)
        for name in ("page", "limit"):
            if len(request.query_params.getlist(name)) > 1:
                raise HTTPException(400, f"{name} must appear only once.")
        page_number = positive_integer(page, "page")
        page_size = positive_integer(limit, "limit", 100)
        offset = (page_number - 1) * page_size
        if offset > MAX_SAFE_INTEGER:
            raise HTTPException(400, "Requested page is too large.")
        condition, parameters = "1 = 1", ()
        if user["role"] == "PROFESSOR":
            condition = """(EXISTS (SELECT 1 FROM enrollments e JOIN courses c ON c.course_id = e.course_id
                WHERE e.student_id = u.user_id AND e.status = 'ACTIVE' AND c.professor_id = ?)
                OR EXISTS (SELECT 1 FROM attendance a JOIN class_sessions cs ON cs.session_id = a.session_id
                JOIN courses c ON c.course_id = cs.course_id WHERE a.student_id = u.user_id AND c.professor_id = ?))"""
            parameters = (user["user_id"], user["user_id"])
        where = " FROM users u WHERE u.role = 'STUDENT' AND u.is_active = 1 AND " + condition
        with open_database(target) as connection:
            total = connection.execute("SELECT COUNT(*)" + where, parameters).fetchone()[0]
            data = rows(connection.execute("SELECT u.user_id, u.university_id, u.full_name" + where +
                " ORDER BY u.university_id, u.user_id LIMIT ? OFFSET ?", (*parameters, page_size, offset)))
        return {"data": data, "pagination": {"page": page_number, "limit": page_size,
                "total": total, "total_pages": (total + page_size - 1) // page_size}}

    @app.get("/api/courses", tags=["Courses"])
    def courses(user=Depends(auth.current_user)):
        condition, parameters = course_scope(user)
        with open_database(target) as connection:
            return {"data": rows(connection.execute("""
                SELECT c.course_id, c.course_code, c.course_name, c.professor_id, c.semester, c.academic_year
                FROM courses c WHERE """ + condition + " ORDER BY c.course_code", parameters))}

    @app.get("/api/sessions", tags=["Sessions"])
    def sessions(user=Depends(auth.current_user)):
        with open_database(target) as connection:
            return {"data": list_sessions(connection, user)}

    @app.get("/api/sessions/{session_id}/attendance", tags=["Attendance"])
    def attendance(session_id: str, user=Depends(auth.current_user)):
        with open_database(target) as connection:
            return session_report(connection, session_id, user)

    @app.get("/api/sessions/{session_id}/summary", tags=["Attendance"])
    def summary(session_id: str, user=Depends(auth.current_user)):
        staff_only(user)
        with open_database(target) as connection:
            report = session_report(connection, session_id, user)
        counts = {"total_students": len(report["data"]), "present": 0, "late": 0, "absent": 0,
                  "left_early": 0, "excused": 0, "pending": 0, "not_applicable": 0}
        for row in report["data"]:
            counts[row["status"].lower()] += 1
        return {"session": report["session"], "summary": counts}

    @app.get('/api/me/courses', tags=['Student workspace'])
    def student_courses(user=Depends(auth.current_user)):
        if user['role']!='STUDENT':raise HTTPException(403,'Student access required.')
        condition,parameters=course_scope(user)
        with open_database(target) as connection:
            return {'data':rows(connection.execute("""SELECT c.course_id,c.course_code,c.course_name,c.semester,c.academic_year,
                p.full_name AS professor_name,p.university_id AS professor_university_id,
                COALESCE(e.status,'HISTORY_ONLY') AS enrollment_status,COALESCE(t.archived,0) AS archived
                FROM courses c JOIN users p ON p.user_id=c.professor_id
                LEFT JOIN enrollments e ON e.course_id=c.course_id AND e.student_id=?
                LEFT JOIN academic_terms t ON t.name=c.semester AND t.academic_year=c.academic_year
                WHERE """+condition+' ORDER BY c.course_code',(user['user_id'],*parameters)))}

    @app.get('/api/me/meetings', tags=['Student workspace'])
    def student_meetings(user=Depends(auth.current_user)):
        if user['role']!='STUDENT':raise HTTPException(403,'Student access required.')
        with open_database(target) as connection:
            rooms={row['classroom_id']:dict(row) for row in connection.execute('SELECT classroom_id,building_name,room_number FROM classrooms')}
            meetings=list_sessions(connection,user)
            for meeting in meetings:
                room=rooms.get(meeting['classroom_id'],{})
                meeting['building_name']=room.get('building_name')
                meeting['room_number']=room.get('room_number')
                meeting['checkin']=window_info(meeting)
            return {'data':meetings}

    @app.get('/api/me/profile', tags=['Student workspace'])
    def student_profile(user=Depends(auth.current_user)):
        if user['role']!='STUDENT':raise HTTPException(403,'Student access required.')
        with open_database(target) as connection:
            account=connection.execute('SELECT device_hash FROM users WHERE user_id=?',(user['user_id'],)).fetchone()
            return {'data':{**public_user(user),'device_registered':bool(account['device_hash'])}}

    @app.get("/api/me/attendance", tags=["Attendance"])
    def my_attendance(user=Depends(auth.current_user)):
        if user["role"] != "STUDENT":
            raise HTTPException(403, "This endpoint is for student accounts.")
        data = []
        with open_database(target) as connection:
            for session in list_sessions(connection, user):
                report = session_report(connection, str(session["session_id"]), user)
                for record in report["data"]:
                    data.append({**record, "session": report["session"]})
            enrich_history(connection, data, user["user_id"])
        return {"data": data}

    @app.get("/api/students/{student_id}/attendance-history", tags=["Attendance"])
    def student_history(student_id: str, user=Depends(auth.current_user)):
        staff_only(user)
        identifier = positive_integer(student_id, "Student ID")
        condition, parameters = course_scope(user)
        with open_database(target) as connection:
            student = connection.execute("""SELECT user_id, university_id, full_name FROM users
                WHERE user_id=? AND role='STUDENT'""", (identifier,)).fetchone()
            accessible = connection.execute("""SELECT 1 FROM courses c WHERE """ + condition + """
                AND (EXISTS (SELECT 1 FROM enrollments e WHERE e.course_id=c.course_id AND e.student_id=?)
                OR EXISTS (SELECT 1 FROM attendance a JOIN class_sessions cs ON cs.session_id=a.session_id
                    WHERE cs.course_id=c.course_id AND a.student_id=?)) LIMIT 1""",
                (*parameters, identifier, identifier)).fetchone()
            if student is None or (not accessible and user["role"] != "ADMIN"):
                raise HTTPException(404, "Student not found in your courses.")
            history = []
            for session in list_sessions(connection, user):
                relevant = connection.execute("""SELECT 1 WHERE EXISTS (
                    SELECT 1 FROM enrollments WHERE course_id=? AND student_id=? AND status='ACTIVE')
                    OR EXISTS (SELECT 1 FROM attendance WHERE session_id=? AND student_id=?)
                    OR EXISTS (SELECT 1 FROM session_roster_members WHERE session_id=? AND student_id=?)""",
                    (session['course_id'], identifier, session['session_id'], identifier, session['session_id'], identifier)).fetchone()
                if not relevant:
                    continue
                report = session_report(connection, str(session['session_id']), user)
                for record in report['data']:
                    if record['student_id'] == identifier:
                        history.append({**record, 'session': report['session']})
            enrich_history(connection, history, identifier)
            return {'student': dict(student), 'data': history,
                    'scope': 'Attendance in courses you are authorized to view.'}

    @app.get("/api/courses/{course_id}/students", tags=["Enrollments"])
    def course_students(course_id: str, user=Depends(auth.current_user)):
        course_number = positive_integer(course_id, "course ID")
        with open_database(target) as connection:
            owned_course(connection, course_number, user)
            return {"data": rows(connection.execute("""
                SELECT u.user_id, u.university_id, u.full_name, e.status
                FROM enrollments e JOIN users u ON u.user_id = e.student_id
                WHERE e.course_id = ? ORDER BY u.university_id
            """, (course_number,)))}

    @app.post("/api/courses/{course_id}/enrollments", tags=["Enrollments"])
    def enroll(course_id: str, body: EnrollmentInput, user=Depends(auth.current_user)):
        course_number = positive_integer(course_id, "course ID")
        with open_database(target, write=True) as connection:
            connection.execute("BEGIN IMMEDIATE")
            owned_course(connection, course_number, user)
            course_writable(connection, course_number)
            preserve_history(connection, course_number)
            student = connection.execute("""
                SELECT user_id FROM users WHERE university_id = ? AND role = 'STUDENT' AND is_active = 1
            """, (body.university_id,)).fetchone()
            if student is None:
                raise HTTPException(404, "Active student not found.")
            connection.execute("""
                INSERT INTO enrollments(course_id, student_id, status) VALUES (?, ?, 'ACTIVE')
                ON CONFLICT(course_id, student_id) DO UPDATE SET status = 'ACTIVE'
            """, (course_number, student["user_id"]))
            audit_admin_change(connection, user, 'ENROLL', 'courses', course_number, {'student_id': student['user_id'], 'status': 'ACTIVE'})
        return {"course_id": course_number, "student_id": student["user_id"], "status": "ACTIVE"}

    @app.patch("/api/courses/{course_id}/enrollments/{student_id}", tags=["Enrollments"])
    def update_enrollment(course_id: str, student_id: str, body: EnrollmentStatus, user=Depends(auth.current_user)):
        course_number = positive_integer(course_id, "course ID")
        student_number = positive_integer(student_id, "student ID")
        with open_database(target, write=True) as connection:
            connection.execute("BEGIN IMMEDIATE")
            owned_course(connection, course_number, user)
            course_writable(connection, course_number)
            preserve_history(connection, course_number)
            if body.status == "ACTIVE" and not connection.execute(
                "SELECT 1 FROM users WHERE user_id = ? AND role = 'STUDENT' AND is_active = 1", (student_number,)
            ).fetchone():
                raise HTTPException(404, "Active student not found.")
            result = connection.execute("UPDATE enrollments SET status = ? WHERE course_id = ? AND student_id = ?",
                                        (body.status, course_number, student_number))
            if result.rowcount != 1:
                raise HTTPException(404, "Enrollment not found.")
            audit_admin_change(connection, user, 'ENROLLMENT_STATUS', 'courses', course_number, {'student_id': student_number, 'status': body.status})
        return {"course_id": course_number, "student_id": student_number, "status": body.status}

    app.include_router(create_operations_router(target, auth, session_report, list_sessions))
    app.include_router(create_decision_router(target, auth))
    app.include_router(create_admin_router(target, auth))
    app.include_router(create_session_router(target, auth))
    app.include_router(create_detection_router(target, auth))
    app.include_router(create_movement_router(target, auth))
    return app
