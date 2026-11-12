"""Initialize a reproducible fictional classroom database without overwriting existing files."""
import argparse
from contextlib import closing
from datetime import timedelta
from pathlib import Path
import sqlite3
from attendance_clock import now_seoul
from governance import initialize_governance


def initialize(path):
    path=Path(path).resolve()
    path.parent.mkdir(parents=True,exist_ok=True)
    with path.open('xb'):
        pass
    schema=Path(__file__).resolve().parents[1]/'database/schema.sql'
    with closing(sqlite3.connect(path)) as c:
        c.executescript(schema.read_text(encoding='utf-8'))
        with c:
            professors=[(3,'P001','Demo Professor A'),(48,'P002','Demo Java Professor'),(49,'P003','Demo Database Professor'),(50,'P004','Demo Data Structures Professor'),(51,'P005','Demo Networks Professor')]
            c.executemany("INSERT INTO users(user_id,university_id,full_name,role,is_active) VALUES(?,?,?,'PROFESSOR',1)",professors)
            names=['Demo Student One','Demo Student Two','Demo Student Three','Demo Student Four']
            for number in range(1,46):
                identifier=number if number<3 else number+1
                name=names[number-1] if number<=len(names) else f'Demo Student {number:02d}'
                c.execute("INSERT INTO users(user_id,university_id,full_name,email,role) VALUES(?,?,?,?,'STUDENT')",(identifier,f'S{1000+number}',name,f'student{number}@example.invalid'))
            rooms=[(1,'Demo Campus','301','3'),(2,'Demo Teaching Building','101','1'),(3,'Demo Teaching Building','102','1'),(4,'Demo Teaching Building','201','2'),(5,'Demo Computing Lab','101','1'),(6,'Demo Computing Lab','202','2'),(7,'Demo Engineering Building','301','3')]
            c.executemany('INSERT INTO classrooms(classroom_id,building_name,room_number,floor) VALUES(?,?,?,?)',rooms)
            courses=[(1,'CSE-SE-DEMO','Embedded Systems Lab',3),(2,'DEMO-SE101','Software Engineering (Demo)',48),(3,'DEMO-DB201','Database Systems (Demo)',49),(4,'DEMO-DS201','Data Structures (Demo)',50),(5,'DEMO-CN301','Computer Networks (Demo)',51),(6,'DEMO-OS301','Operating Systems (Demo)',3),(7,'DEMO-AI301','Introduction to Artificial Intelligence (Demo)',3),(8,'DEMO-JAVA201','Java Programming (Demo)',48)]
            year=now_seoul().year
            c.executemany("INSERT INTO courses(course_id,course_code,course_name,professor_id,semester,academic_year) VALUES(?,?,?,?,'Fall',?)",[(*course,year) for course in courses])
            c.execute("INSERT INTO enrollments(course_id,student_id,status) SELECT c.course_id,u.user_id,'ACTIVE' FROM courses c CROSS JOIN users u WHERE u.role='STUDENT'")
            c.execute("INSERT INTO beacons(beacon_id,classroom_id,beacon_uuid,label,status) VALUES(1,1,'00000000-0000-0000-0000-000000000001','Demo classroom beacon','ACTIVE')")
            day=(now_seoul().date()-timedelta(days=1)).isoformat()
            c.execute("INSERT INTO class_sessions(session_id,course_id,classroom_id,session_date,start_time,end_time,status,attendance_window_before_minutes,attendance_window_after_minutes) VALUES(1,1,1,?,'10:00:00','11:30:00','COMPLETED',10,20)",(day,))
            c.execute("INSERT INTO attendance(student_id,session_id,status,entry_time,verification_method) VALUES(1,1,'PRESENT',?,'MANUAL')",(day+'T10:02:15+09:00',))
            c.execute("INSERT INTO attendance(student_id,session_id,status,verification_method) VALUES(2,1,'ABSENT','MANUAL')")
            assert not c.execute('PRAGMA foreign_key_check').fetchall()
    initialize_governance(path)
    return path

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--path',type=Path,default=Path(__file__).resolve().parents[1]/'Attendance_Updated.db')
    args=parser.parse_args()
    try:
        print('Created fictional demo database:',initialize(args.path))
        print('45 students: S1001-S1045; five professors: P001-P005; eight courses; seven classrooms.')
        print('All 45 students are enrolled in every course. No passwords or admin accounts are seeded.')
        print('Run Create Admin.cmd and Set Password.cmd to create credentials locally.')
    except FileExistsError:
        parser.exit(1,'Database already exists. Nothing was overwritten. Use --path for a new database.\n')
