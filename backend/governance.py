"""Additive term, security and historical roster storage."""
from fastapi import HTTPException
from db import open_database

def initialize_governance(path):
    with open_database(path,write=True) as c:
        c.executescript('''
        CREATE TABLE IF NOT EXISTS academic_terms(term_id INTEGER PRIMARY KEY, name TEXT NOT NULL,
            academic_year INTEGER NOT NULL, archived INTEGER NOT NULL DEFAULT 0, UNIQUE(name,academic_year));
        CREATE TABLE IF NOT EXISTS account_security(user_id INTEGER PRIMARY KEY REFERENCES users(user_id),
            must_change_password INTEGER NOT NULL DEFAULT 0);
        CREATE TABLE IF NOT EXISTS session_roster_snapshots(session_id INTEGER PRIMARY KEY REFERENCES class_sessions(session_id),
            captured_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE IF NOT EXISTS session_roster_members(session_id INTEGER NOT NULL REFERENCES class_sessions(session_id),
            student_id INTEGER NOT NULL REFERENCES users(user_id), PRIMARY KEY(session_id,student_id));
        INSERT OR IGNORE INTO academic_terms(name,academic_year)
            SELECT DISTINCT semester,academic_year FROM courses WHERE semester IS NOT NULL AND academic_year IS NOT NULL;
        CREATE TABLE IF NOT EXISTS correction_requests(request_id INTEGER PRIMARY KEY,student_id INTEGER NOT NULL REFERENCES users(user_id),
            session_id INTEGER NOT NULL REFERENCES class_sessions(session_id),requested_status TEXT NOT NULL,reason TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'PENDING',reviewed_by INTEGER REFERENCES users(user_id),review_reason TEXT,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,reviewed_at TEXT);
        CREATE UNIQUE INDEX IF NOT EXISTS one_pending_correction ON correction_requests(student_id,session_id) WHERE status='PENDING';
        ''')

def snapshot_session(c,session_id):
    if c.execute('SELECT 1 FROM session_roster_snapshots WHERE session_id=?',(session_id,)).fetchone():return
    course=c.execute('SELECT course_id FROM class_sessions WHERE session_id=?',(session_id,)).fetchone()
    c.execute('INSERT INTO session_roster_snapshots(session_id) VALUES(?)',(session_id,))
    c.execute('''INSERT OR IGNORE INTO session_roster_members(session_id,student_id)
        SELECT ?,student_id FROM enrollments WHERE course_id=? AND status='ACTIVE'
        UNION SELECT ?,student_id FROM attendance WHERE session_id=?''',(session_id,course['course_id'],session_id,session_id))

def preserve_history(c,course_id):
    for row in c.execute("SELECT session_id FROM class_sessions WHERE course_id=? AND status='COMPLETED'",(course_id,)).fetchall():
        snapshot_session(c,row['session_id'])

def course_writable(c,course_id):
    if c.execute('''SELECT 1 FROM courses c JOIN academic_terms t ON t.name=c.semester AND t.academic_year=c.academic_year
        WHERE c.course_id=? AND t.archived=1''',(course_id,)).fetchone():
        raise HTTPException(409,'This semester is archived. Restore it before making changes.')
