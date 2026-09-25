"""Create a fresh fictional demo database. Never overwrite an existing database."""
import argparse
from contextlib import closing
from datetime import date, timedelta
from pathlib import Path
import sqlite3


def initialize(path):
    path = Path(path).resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    # Exclusive creation protects existing databases, including live student records.
    with path.open('xb'):
        pass
    schema = Path(__file__).resolve().parents[1] / 'database' / 'schema.sql'
    with closing(sqlite3.connect(path)) as c:
        c.executescript(schema.read_text(encoding='utf-8'))
        with c:
            c.execute("INSERT INTO users(user_id,university_id,full_name,role) VALUES (3,'P001','Demo Professor','PROFESSOR')")
            names = ['Kim Min-jun','Lee Ji-woo','Demo Student Three','Demo Student Four','Demo Student Five']
            for number in range(1,46):
                identifier = number if number < 3 else number + 1
                name = names[number-1] if number <= len(names) else f'Demo Student {number:02d}'
                c.execute("INSERT INTO users(user_id,university_id,full_name,email,role) VALUES (?,?,?,?,'STUDENT')",
                          (identifier, f'S{1000+number}', name, f'student{number}@example.invalid'))
            c.execute("INSERT INTO classrooms(classroom_id,building_name,room_number,floor) VALUES (1,'Demo Campus','301','3')")
            c.execute("INSERT INTO courses(course_id,course_code,course_name,professor_id,semester,academic_year) VALUES (1,'CSE-SE-DEMO','Embedded Systems Lab',3,'Fall',2026)")
            c.execute("INSERT INTO enrollments(course_id,student_id,status) SELECT 1,user_id,'ACTIVE' FROM users WHERE role='STUDENT'")
            day = (date.today()-timedelta(days=1)).isoformat()
            c.execute("INSERT INTO class_sessions(session_id,course_id,classroom_id,session_date,start_time,end_time,status) VALUES (1,1,1,?,'10:00:00','11:30:00','COMPLETED')",(day,))
            c.execute("INSERT INTO attendance(student_id,session_id,status,entry_time,verification_method) VALUES (1,1,'PRESENT',?,'MANUAL')",(day+' 10:02:15',))
            c.execute("INSERT INTO attendance(student_id,session_id,status,verification_method) VALUES (2,1,'ABSENT','MANUAL')")
            assert not c.execute('PRAGMA foreign_key_check').fetchall()
    return path


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--path', type=Path, default=Path(__file__).resolve().parents[1]/'Attendance_Updated.db')
    args = parser.parse_args()
    try:
        print('Created demo database:', initialize(args.path))
        print('45 fictional students: S1001-S1045. Professor: P001.')
        print('No passwords are set. Run set_password.py to enable an account.')
    except FileExistsError:
        parser.exit(1, 'Database already exists. Nothing was overwritten. Use --path for a new database.\n')
