"""Authorization rules shared by reporting and enrollment routes."""
from fastapi import HTTPException

def staff_only(user):
    if user["role"] not in ("PROFESSOR", "ADMIN"):
        raise HTTPException(403, "Professor access is required.")

def owned_course(connection, course_id, user):
    staff_only(user)
    course = connection.execute("SELECT * FROM courses WHERE course_id = ?", (course_id,)).fetchone()
    if course is None or (user["role"] == "PROFESSOR" and course["professor_id"] != user["user_id"]):
        raise HTTPException(404, "Course not found.")
    return course

def authorize_session(connection, session, user):
    if user["role"] == "ADMIN":
        return
    if user["role"] == "PROFESSOR":
        if session["professor_id"] == user["user_id"]:
            return
    elif user["role"] == "STUDENT":
        enrolled = connection.execute(
            "SELECT 1 FROM enrollments WHERE course_id = ? AND student_id = ? AND status = 'ACTIVE'",
            (session["course_id"], user["user_id"]),
        ).fetchone()
        recorded = connection.execute(
            "SELECT 1 FROM attendance WHERE session_id = ? AND student_id = ?",
            (session["session_id"], user["user_id"]),
        ).fetchone()
        snapshot = connection.execute('SELECT 1 FROM session_roster_members WHERE session_id=? AND student_id=?', (session['session_id'], user['user_id'])).fetchone()
        frozen=connection.execute('SELECT 1 FROM session_roster_snapshots WHERE session_id=?',(session['session_id'],)).fetchone()
        if (enrolled and not frozen) or recorded or snapshot:
            return
    raise HTTPException(404, "Session not found.")

def course_scope(user):
    if user["role"] == "ADMIN":
        return "1 = 1", ()
    if user["role"] == "PROFESSOR":
        return "c.professor_id = ?", (user["user_id"],)
    return """(EXISTS (SELECT 1 FROM enrollments e WHERE e.course_id = c.course_id
              AND e.student_id = ? AND e.status = 'ACTIVE')
              OR EXISTS (SELECT 1 FROM attendance a JOIN class_sessions cs ON cs.session_id = a.session_id
              WHERE cs.course_id = c.course_id AND a.student_id = ?)
              OR EXISTS (SELECT 1 FROM session_roster_members m JOIN class_sessions s ON s.session_id=m.session_id WHERE s.course_id=c.course_id AND m.student_id=?))""", (user["user_id"], user["user_id"], user["user_id"])

def session_scope(user):
    if user["role"] == "ADMIN":
        return "1 = 1", ()
    if user["role"] == "PROFESSOR":
        return "c.professor_id = ?", (user["user_id"],)
    return """(EXISTS (SELECT 1 FROM enrollments e WHERE e.course_id = cs.course_id
              AND e.student_id = ? AND e.status = 'ACTIVE' AND NOT EXISTS(SELECT 1 FROM session_roster_snapshots f WHERE f.session_id=cs.session_id))
              OR EXISTS (SELECT 1 FROM attendance a WHERE a.session_id = cs.session_id
              AND a.student_id = ?)
              OR EXISTS (SELECT 1 FROM session_roster_members m WHERE m.session_id=cs.session_id AND m.student_id=?))""", (user["user_id"], user["user_id"], user["user_id"])
