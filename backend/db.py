"""SQLite access: read-only by default, explicit transactions for account and enrollment writes."""
import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent
REQUIRED_COLUMNS = {
    "classrooms": {"classroom_id", "building_name", "room_number", "floor"},
    "auth_sessions": {"token_hash", "user_id", "created_at", "expires_at"},
    "users": {"user_id", "university_id", "full_name", "role", "is_active", "password_hash", "updated_at"},
    "courses": {"course_id", "course_code", "course_name", "professor_id", "semester", "academic_year"},
    "enrollments": {"course_id", "student_id", "status"},
    "class_sessions": {"session_id", "course_id", "classroom_id", "session_date", "start_time", "end_time", "status", "late_after_minutes", "attendance_window_before_minutes", "attendance_window_after_minutes"},
    "attendance": {"attendance_id", "student_id", "session_id", "status", "entry_time", "exit_time", "verification_method"},
}

def database_path(value=None):
    return (PROJECT_ROOT / (value or os.getenv("DATABASE_PATH", "../Attendance_Updated.db"))).resolve()

@contextmanager
def open_database(path=None, *, write=False):
    target = database_path(path)
    if not target.is_file():
        raise FileNotFoundError(f"Database file not found: {target}")
    connection = sqlite3.connect(target.as_uri() + ("?mode=rw" if write else "?mode=ro"), uri=True, timeout=5)
    connection.row_factory = sqlite3.Row
    try:
        connection.execute("PRAGMA foreign_keys = ON")
        yield connection
        if write:
            connection.commit()
    except BaseException:
        if write:
            connection.rollback()
        raise
    finally:
        connection.close()

def validate_schema(connection):
    for table, expected in REQUIRED_COLUMNS.items():
        actual = {row["name"] for row in connection.execute(f"PRAGMA table_info({table})")}
        missing = expected - actual
        if missing:
            raise RuntimeError(f"Database schema mismatch in {table}: missing {', '.join(sorted(missing))}")

def rows(cursor):
    return [dict(row) for row in cursor]

