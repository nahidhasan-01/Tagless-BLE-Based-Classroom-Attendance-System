"""Administration operations and role-scoped attendance correction workflow."""
import csv
import io
import sqlite3
import time
from datetime import date, datetime, timezone
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field
from db import open_database, rows
from admin import Account, audit_admin_change
from auth import hash_password
from governance import course_writable, preserve_history
from permissions import owned_course, authorize_session
from decisions import Decision

class Input(BaseModel):
    model_config=ConfigDict(extra='forbid',str_strip_whitespace=True)
class Term(Input):
    name:str=Field(min_length=1,max_length=40)
    academic_year:int=Field(ge=2000,le=2200)
class Archive(Input):
    archived:bool
class BulkEnrollment(Input):
    course_id:int=Field(gt=0)
    university_ids:list[str]=Field(min_length=1,max_length=500)
class ImportAccounts(Input):
    accounts:list[Account]=Field(min_length=1,max_length=500)
class Review(Input):
    approved:bool
    reason:str=Field(min_length=3,max_length=1000)
class Correction(Input):
    session_id:int=Field(gt=0)
    requested_status:Literal['PRESENT','LATE','ABSENT','LEFT_EARLY','EXCUSED']
    reason:str=Field(min_length=3,max_length=1000)

def create_operations_router(path,auth,report,list_sessions):
    router=APIRouter()
    def admin(user=Depends(auth.current_user)):
        if user['role']!='ADMIN':raise HTTPException(403,'Administrator access required.')
        return user

    @router.get('/api/admin/terms',tags=['Administration'])
    def terms(user=Depends(admin)):
        with open_database(path) as c:
            return {'data':rows(c.execute('''SELECT t.*, (SELECT COUNT(*) FROM courses c WHERE c.semester=t.name AND c.academic_year=t.academic_year) AS course_count
                FROM academic_terms t ORDER BY academic_year DESC,name'''))}
    @router.post('/api/admin/terms',status_code=201,tags=['Administration'])
    def add_term(body:Term,user=Depends(admin)):
        try:
            with open_database(path,write=True) as c:
                identifier=c.execute('INSERT INTO academic_terms(name,academic_year) VALUES(?,?)',(body.name,body.academic_year)).lastrowid
                audit_admin_change(c,user,'CREATE','academic_terms',identifier,body.model_dump())
        except sqlite3.IntegrityError:raise HTTPException(409,'This semester already exists.')
        return {'message':'Semester created.'}
    @router.patch('/api/admin/terms/{identifier}',tags=['Administration'])
    def archive(identifier:int,body:Archive,user=Depends(admin)):
        with open_database(path,write=True) as c:
            c.execute('BEGIN IMMEDIATE')
            term=c.execute('SELECT * FROM academic_terms WHERE term_id=?',(identifier,)).fetchone()
            if not term:raise HTTPException(404,'Semester not found.')
            if body.archived:
                if c.execute("""SELECT 1 FROM class_sessions s JOIN courses c ON c.course_id=s.course_id
                    WHERE c.semester=? AND c.academic_year=? AND s.status='ACTIVE'""",(term['name'],term['academic_year'])).fetchone():raise HTTPException(409,'Close active meetings before archiving this semester.')
                for course in c.execute('SELECT course_id FROM courses WHERE semester=? AND academic_year=?',(term['name'],term['academic_year'])).fetchall():preserve_history(c,course['course_id'])
            c.execute('UPDATE academic_terms SET archived=? WHERE term_id=?',(body.archived,identifier))
            audit_admin_change(c,user,'ARCHIVE' if body.archived else 'RESTORE','academic_terms',identifier,{})
        return {'message':'Semester updated.'}

    @router.post('/api/admin/bulk-enrollment',tags=['Administration'])
    def bulk_enroll(body:BulkEnrollment,user=Depends(admin)):
        with open_database(path,write=True) as c:
            c.execute('BEGIN IMMEDIATE');owned_course(c,body.course_id,user);course_writable(c,body.course_id)
            students=[]
            for identifier in dict.fromkeys(body.university_ids):
                student=c.execute("SELECT user_id FROM users WHERE university_id=? AND role='STUDENT' AND is_active=1",(identifier,)).fetchone()
                if not student:raise HTTPException(422,'Every ID must identify an active student. No enrollments were changed.')
                students.append(student[0])
            preserve_history(c,body.course_id)
            for student in students:c.execute("INSERT INTO enrollments(course_id,student_id,status) VALUES(?,?,'ACTIVE') ON CONFLICT(course_id,student_id) DO UPDATE SET status='ACTIVE'",(body.course_id,student))
            audit_admin_change(c,user,'BULK_ENROLL','courses',body.course_id,{'students':len(students)})
        return {'message':f'{len(students)} students enrolled.'}

    @router.post('/api/admin/import-accounts',status_code=201,tags=['Administration'])
    def import_accounts(body:ImportAccounts,user=Depends(admin)):
        identifiers=[account.university_id for account in body.accounts]
        if len(identifiers)!=len(set(identifiers)):raise HTTPException(422,'Duplicate university IDs in import.')
        if any(not account.password or not account.is_active or account.device_hash for account in body.accounts):raise HTTPException(422,'Imports require active accounts with passwords and no device tags. Assign tags individually after import.')
        encoded=[hash_password(account.password.get_secret_value()) for account in body.accounts]
        try:
            with open_database(path,write=True) as c:
                c.execute('BEGIN IMMEDIATE')
                for account,password in zip(body.accounts,encoded):
                    if c.execute('SELECT 1 FROM users WHERE university_id=?',(account.university_id,)).fetchone():raise HTTPException(409,'An imported ID already exists. No accounts were created.')
                    identifier=c.execute('INSERT INTO users(university_id,full_name,role,is_active,password_hash) VALUES(?,?,?,1,?)',(account.university_id,account.full_name,account.role,password)).lastrowid
                    c.execute('INSERT INTO account_security(user_id,must_change_password) VALUES(?,1)',(identifier,))
                    audit_admin_change(c,user,'IMPORT','users',identifier,{'university_id':account.university_id,'role':account.role})
        except sqlite3.IntegrityError:raise HTTPException(409,'An imported account conflicts with existing data. No accounts were created.')
        return {'message':f'{len(body.accounts)} accounts imported. Password changes required on first sign-in.'}

    @router.get('/api/admin/security',tags=['Administration'])
    def security(user=Depends(admin)):
        with open_database(path) as c:
            return {'data':rows(c.execute('''SELECT u.user_id,u.university_id,u.full_name,u.role,u.is_active,
                COALESCE(a.must_change_password,0) AS must_change_password,
                (SELECT COUNT(*) FROM auth_sessions s WHERE s.user_id=u.user_id AND s.expires_at>?) AS active_sessions
                FROM users u LEFT JOIN account_security a ON a.user_id=u.user_id ORDER BY u.university_id''',(int(time.time()),)))}
    @router.post('/api/admin/security/{identifier}/revoke',tags=['Administration'])
    def revoke(identifier:int,user=Depends(admin)):
        with open_database(path,write=True) as c:
            if not c.execute('SELECT 1 FROM users WHERE user_id=?',(identifier,)).fetchone():raise HTTPException(404,'Account not found.')
            c.execute('DELETE FROM auth_sessions WHERE user_id=?',(identifier,))
            audit_admin_change(c,user,'REVOKE_SESSIONS','users',identifier,{})
        return {'message':'All sessions revoked.'}
    @router.post('/api/admin/security/{identifier}/require-password-change',tags=['Administration'])
    def require_change(identifier:int,user=Depends(admin)):
        with open_database(path,write=True) as c:
            if not c.execute('SELECT 1 FROM users WHERE user_id=?',(identifier,)).fetchone():raise HTTPException(404,'Account not found.')
            c.execute('INSERT INTO account_security(user_id,must_change_password) VALUES(?,1) ON CONFLICT(user_id) DO UPDATE SET must_change_password=1',(identifier,))
            c.execute('DELETE FROM auth_sessions WHERE user_id=?',(identifier,))
            audit_admin_change(c,user,'REQUIRE_PASSWORD_CHANGE','users',identifier,{})
        return {'message':'Password change required at the next sign-in.'}

    @router.get('/api/admin/device-health',tags=['Administration'])
    def devices(user=Depends(admin)):
        with open_database(path) as c:
            beacons=rows(c.execute('''SELECT b.beacon_id,b.label,b.status,r.building_name,r.room_number,
                (SELECT MAX(d.detected_at) FROM detection_logs d WHERE d.beacon_id=b.beacon_id) AS last_detection
                FROM beacons b JOIN classrooms r ON r.classroom_id=b.classroom_id ORDER BY b.beacon_id'''))
        for beacon in beacons:
            beacon['signal']='NEVER_REPORTED'
            if beacon['last_detection']:
                try:
                    stamp=datetime.fromisoformat(beacon['last_detection'].replace('Z','+00:00'))
                    if stamp.tzinfo is None:beacon['signal']='TIMEZONE_UNKNOWN'
                    else:beacon['signal']='RECENT' if (datetime.now(timezone.utc)-stamp).total_seconds()<=300 else 'STALE'
                except ValueError:beacon['signal']='TIME_UNKNOWN'
        return {'data':beacons,'note':'Last stored detection, not a heartbeat. No packets does not prove a device is offline. Recent means within 5 minutes.'}

    @router.get('/api/admin/export-attendance',tags=['Administration'])
    def export(course_id:int|None=None,student_id:int|None=None,date_from:date|None=None,date_to:date|None=None,status:Literal['PRESENT','LATE','ABSENT','LEFT_EARLY','EXCUSED','PENDING','NOT_APPLICABLE']|None=None,user=Depends(admin)):
        if date_from and date_to and date_from>date_to:raise HTTPException(422,'Start date must be before end date.')
        output=io.StringIO();writer=csv.writer(output)
        writer.writerow(['Course','Date','University ID','Student','Status','Entry','Exit','Inferred','Professor marked absent','Suspected cheating','Decision reason','Recorded by'])
        def safe(value):
            text='' if value is None else str(value)
            return "'"+text if text.lstrip().startswith(('=','+','-','@')) else text
        with open_database(path) as c:
            for session in list_sessions(c,user):
                if course_id and session['course_id']!=course_id:continue
                if date_from and session['session_date']<date_from.isoformat():continue
                if date_to and session['session_date']>date_to.isoformat():continue
                decisions={r['student_id']:dict(r) for r in c.execute('''SELECT d.*,u.full_name AS recorded_by FROM attendance_decisions d
                    JOIN users u ON u.user_id=d.actor_id WHERE d.session_id=? ORDER BY decision_id''',(session['session_id'],))}
                for row in report(c,str(session['session_id']),user)['data']:
                    if student_id and row['student_id']!=student_id:continue
                    if status and row['status']!=status:continue
                    decision=decisions.get(row['student_id'])
                    writer.writerow([safe(v) for v in [session['course_code'],session['session_date'],row['university_id'],row['full_name'],row['status'],row['entry_time'],row['exit_time'],row['inferred'],bool(decision and decision['actor_role']=='PROFESSOR' and decision['status']=='ABSENT' and row['status']=='ABSENT'),bool(decision and decision['suspected_cheating']),decision['reason'] if decision else '',decision['recorded_by'] if decision else '']])
        return Response('\ufeff'+output.getvalue(),media_type='text/csv',headers={'Content-Disposition':'attachment; filename="attendance-report.csv"'})

    def professor(user=Depends(auth.current_user)):
        if user['role'] not in ('PROFESSOR','ADMIN'):raise HTTPException(403,'Staff access required.')
        return user

    @router.get('/api/professor/courses',tags=['Professor'])
    def professor_courses(user=Depends(professor)):
        with open_database(path) as c:
            condition='1=1' if user['role']=='ADMIN' else 'c.professor_id=?'
            parameters=() if user['role']=='ADMIN' else (user['user_id'],)
            return {'data':rows(c.execute("""SELECT c.*,u.full_name AS professor_name,u.university_id AS professor_university_id,
                (SELECT COUNT(*) FROM enrollments e WHERE e.course_id=c.course_id AND e.status='ACTIVE') AS student_count,
                (SELECT COUNT(*) FROM class_sessions s WHERE s.course_id=c.course_id) AS session_count
                FROM courses c JOIN users u ON u.user_id=c.professor_id WHERE """+condition+' ORDER BY c.course_code',parameters))}

    @router.get('/api/professor/export-attendance',tags=['Professor'])
    def professor_export(course_id:int|None=None,student_id:int|None=None,date_from:date|None=None,date_to:date|None=None,status:Literal['PRESENT','LATE','ABSENT','LEFT_EARLY','EXCUSED','PENDING','NOT_APPLICABLE']|None=None,user=Depends(professor)):
        if course_id:
            with open_database(path) as c:owned_course(c,course_id,user)
        return export(course_id=course_id,student_id=student_id,date_from=date_from,date_to=date_to,status=status,user=user)

    @router.get('/api/correction-requests',tags=['Corrections'])
    def requests(user=Depends(auth.current_user)):
        condition='1=1';parameters=()
        if user['role']=='STUDENT':condition='r.student_id=?';parameters=(user['user_id'],)
        elif user['role']=='PROFESSOR':condition='c.professor_id=?';parameters=(user['user_id'],)
        with open_database(path) as c:
            return {'data':rows(c.execute('''SELECT r.*,u.full_name,u.university_id,c.course_code,s.session_date,v.full_name AS reviewer_name
              FROM correction_requests r JOIN users u ON u.user_id=r.student_id JOIN class_sessions s ON s.session_id=r.session_id
              JOIN courses c ON c.course_id=s.course_id LEFT JOIN users v ON v.user_id=r.reviewed_by WHERE '''+condition+' ORDER BY r.request_id DESC',parameters))}
    @router.post('/api/correction-requests',status_code=201,tags=['Corrections'])
    def request_correction(body:Correction,user=Depends(auth.current_user)):
        if user['role']!='STUDENT':raise HTTPException(403,'Only students can submit correction requests.')
        try:
            with open_database(path,write=True) as c:
                c.execute('BEGIN IMMEDIATE')
                session=c.execute('SELECT s.*,c.professor_id FROM class_sessions s JOIN courses c ON c.course_id=s.course_id WHERE session_id=?',(body.session_id,)).fetchone()
                if not session:raise HTTPException(404,'Session not found.')
                authorize_session(c,dict(session),user);course_writable(c,session['course_id'])
                if session['status']!='COMPLETED':raise HTTPException(409,'Corrections can be requested after a meeting is completed.')
                identifier=c.execute('INSERT INTO correction_requests(student_id,session_id,requested_status,reason) VALUES(?,?,?,?)',(user['user_id'],body.session_id,body.requested_status,body.reason)).lastrowid
        except sqlite3.IntegrityError:raise HTTPException(409,'A pending request already exists for this meeting.')
        return {'request_id':identifier,'message':'Correction request submitted.'}
    @router.post('/api/correction-requests/{identifier}/review',tags=['Corrections'])
    def review(identifier:int,body:Review,user=Depends(auth.current_user)):
        if user['role'] not in ('ADMIN','PROFESSOR'):raise HTTPException(403,'Staff review required.')
        with open_database(path,write=True) as c:
            c.execute('BEGIN IMMEDIATE')
            item=c.execute('''SELECT r.*,s.course_id FROM correction_requests r JOIN class_sessions s ON s.session_id=r.session_id WHERE request_id=?''',(identifier,)).fetchone()
            if not item:raise HTTPException(404,'Request not found.')
            owned_course(c,item['course_id'],user);course_writable(c,item['course_id'])
            if item['status']!='PENDING':raise HTTPException(409,'This request has already been reviewed.')
            if body.approved:
                old=c.execute('SELECT attendance_id FROM attendance WHERE student_id=? AND session_id=?',(item['student_id'],item['session_id'])).fetchone()
                if old:c.execute("UPDATE attendance SET status=?,verification_method='MANUAL' WHERE attendance_id=?",(item['requested_status'],old[0]))
                else:c.execute("INSERT INTO attendance(student_id,session_id,status,verification_method) VALUES(?,?,?,'MANUAL')",(item['student_id'],item['session_id'],item['requested_status']))
                previous=c.execute('SELECT suspected_cheating FROM attendance_decisions WHERE student_id=? AND session_id=? ORDER BY decision_id DESC LIMIT 1',(item['student_id'],item['session_id'])).fetchone()
                c.execute('''INSERT INTO attendance_decisions(student_id,session_id,actor_id,actor_role,status,suspected_cheating,reason) VALUES(?,?,?,?,?,?,?)''',(item['student_id'],item['session_id'],user['user_id'],user['role'],item['requested_status'],previous[0] if previous else 0,body.reason))
            destination='APPROVED' if body.approved else 'REJECTED'
            c.execute('UPDATE correction_requests SET status=?,reviewed_by=?,review_reason=?,reviewed_at=CURRENT_TIMESTAMP WHERE request_id=?',(destination,user['user_id'],body.reason,identifier))
            audit_admin_change(c,user,'REVIEW_CORRECTION','correction_requests',identifier,body.model_dump())
        return {'message':'Request '+destination.lower()+'.'}
    return router
