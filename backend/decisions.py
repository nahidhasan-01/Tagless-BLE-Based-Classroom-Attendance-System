"""Reasoned attendance decisions and separately recorded suspected-cheating flags."""
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from governance import course_writable
from db import open_database
from permissions import owned_course, staff_only
from admin import audit_admin_change

class Decision(BaseModel):
    model_config=ConfigDict(extra='forbid',str_strip_whitespace=True)
    status: Literal['PRESENT','LATE','ABSENT','LEFT_EARLY','EXCUSED']
    suspected_cheating: bool | None=None
    reason: str=Field(min_length=3,max_length=1000)

def initialize_decisions(path):
    with open_database(path,write=True) as c:
        c.execute('''CREATE TABLE IF NOT EXISTS attendance_decisions(
          decision_id INTEGER PRIMARY KEY, student_id INTEGER NOT NULL REFERENCES users(user_id),
          session_id INTEGER NOT NULL REFERENCES class_sessions(session_id),
          actor_id INTEGER NOT NULL REFERENCES users(user_id), actor_role TEXT NOT NULL,
          status TEXT NOT NULL, suspected_cheating INTEGER NOT NULL CHECK(suspected_cheating IN (0,1)),
          reason TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)''')

def enrich_history(c,history,student_id):
    decisions={}
    for row in c.execute('''SELECT d.*,u.full_name AS recorded_by FROM attendance_decisions d
        JOIN users u ON u.user_id=d.actor_id WHERE student_id=? ORDER BY decision_id''',(student_id,)):
        decisions[row['session_id']]=dict(row)
    for row in history:
        decision=decisions.get(row['session']['session_id'])
        row['decision']=decision
        row['professor_marked_absent']=bool(decision and decision['actor_role']=='PROFESSOR' and row['status']=='ABSENT' and decision['status']=='ABSENT')
        row['suspected_cheating']=bool(decision and decision['suspected_cheating'])

def create_decision_router(path,auth):
    router=APIRouter()
    @router.put('/api/sessions/{session_id}/students/{student_id}/decision',tags=['Attendance'])
    def decide(session_id:int,student_id:int,body:Decision,user=Depends(auth.current_user)):
        staff_only(user)
        with open_database(path,write=True) as c:
            c.execute('BEGIN IMMEDIATE')
            session=c.execute('SELECT course_id,status FROM class_sessions WHERE session_id=?',(session_id,)).fetchone()
            if not session: raise HTTPException(404,'Session not found.')
            owned_course(c,session['course_id'],user)
            course_writable(c,session['course_id'])
            if session['status'] not in ('ACTIVE','COMPLETED'): raise HTTPException(409,'Decisions require an active or completed meeting.')
            if not c.execute("SELECT 1 FROM users WHERE user_id=? AND role='STUDENT'",(student_id,)).fetchone():raise HTTPException(404,'Student not found.')
            old=c.execute('SELECT attendance_id,status FROM attendance WHERE session_id=? AND student_id=?',(session_id,student_id)).fetchone()
            if not old and not c.execute("""SELECT 1 WHERE EXISTS(SELECT 1 FROM session_roster_members WHERE session_id=? AND student_id=?) OR (NOT EXISTS(SELECT 1 FROM session_roster_snapshots WHERE session_id=?) AND EXISTS(SELECT 1 FROM enrollments WHERE course_id=? AND student_id=? AND status='ACTIVE'))""",(session_id,student_id,session_id,session['course_id'],student_id)).fetchone():raise HTTPException(404,'Student is not in this session roster.')
            flag=body.suspected_cheating
            if flag is None:
                previous=c.execute('SELECT suspected_cheating FROM attendance_decisions WHERE student_id=? AND session_id=? ORDER BY decision_id DESC LIMIT 1',(student_id,session_id)).fetchone()
                flag=bool(previous and previous[0])
            if old:
                c.execute("UPDATE attendance SET status=?,verification_method='MANUAL' WHERE attendance_id=?",(body.status,old['attendance_id']))
            else:
                c.execute("INSERT INTO attendance(student_id,session_id,status,verification_method) VALUES(?,?,?,'MANUAL')",(student_id,session_id,body.status))
            c.execute('''INSERT INTO attendance_decisions(student_id,session_id,actor_id,actor_role,status,suspected_cheating,reason)
              VALUES(?,?,?,?,?,?,?)''',(student_id,session_id,user['user_id'],user['role'],body.status,flag,body.reason))
            audit_admin_change(c,user,'ATTENDANCE_DECISION','class_sessions',session_id,{'student_id':student_id,**body.model_dump(),'suspected_cheating':flag})
        return {'message':'Attendance decision saved.'}
    return router
