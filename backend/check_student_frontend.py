"""Student workspace browser checks use a temporary database and installed Edge."""
from contextlib import closing
from pathlib import Path
import secrets
import socket
import sqlite3
import tempfile
import threading
import time
from urllib.request import urlopen
import uvicorn
from playwright.sync_api import sync_playwright,expect
from app import create_app
from auth import set_account_password
from attendance_clock import now_seoul
from db import database_path

ROOT=Path(__file__).resolve().parent
ARTIFACTS=ROOT/'test-artifacts'

def main():
    ARTIFACTS.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='student-panel-') as directory:
        copy=Path(directory)/'attendance.db'
        with closing(sqlite3.connect(database_path())) as source,closing(sqlite3.connect(copy)) as destination:source.backup(destination)
        password=secrets.token_urlsafe(20)
        with closing(sqlite3.connect(copy)) as c:
            c.execute("UPDATE class_sessions SET status='COMPLETED' WHERE status='ACTIVE'")
            student=c.execute("SELECT user_id FROM users WHERE university_id='S1003'").fetchone()[0]
            java=c.execute("SELECT course_id FROM courses WHERE course_code='DEMO-JAVA201'").fetchone()[0]
            other=c.execute("SELECT course_id FROM courses WHERE course_code='DEMO-SE101'").fetchone()[0]
            room=c.execute('SELECT classroom_id FROM classrooms ORDER BY classroom_id LIMIT 1').fetchone()[0]
            sid=c.execute("INSERT INTO class_sessions(course_id,classroom_id,session_date,start_time,end_time,status) VALUES(?,?,?,'10:00:00','11:30:00','COMPLETED')",(java,room,'2026-11-08')).lastrowid
            c.execute("INSERT INTO attendance(student_id,session_id,status,verification_method) VALUES(?,?,'ABSENT','MANUAL')",(student,sid))
            second=c.execute("INSERT INTO class_sessions(course_id,classroom_id,session_date,start_time,end_time,status) VALUES(?,?,?,'13:00:00','14:30:00','COMPLETED')",(other,room,'2026-11-08')).lastrowid
            c.execute("INSERT INTO attendance(student_id,session_id,status,verification_method) VALUES(?,?,'LATE','MANUAL')",(student,second))
            c.execute("INSERT INTO class_sessions(course_id,classroom_id,session_date,start_time,end_time,status,attendance_window_before_minutes,attendance_window_after_minutes) VALUES(?,?,?,'10:00:00','11:30:00','ACTIVE',10,20)",(java,room,now_seoul().date().isoformat()))
            c.execute('DELETE FROM account_security WHERE user_id IN (?,(SELECT user_id FROM users WHERE university_id=?))',(student,'P002'))
            c.commit()
        set_account_password(copy,'S1003',password);set_account_password(copy,'P002',password)
        with socket.socket() as probe:probe.bind(('127.0.0.1',0));port=probe.getsockname()[1]
        address=f'http://127.0.0.1:{port}'
        server=uvicorn.Server(uvicorn.Config(create_app(copy),host='127.0.0.1',port=port,log_level='warning'))
        thread=threading.Thread(target=server.run,daemon=True);thread.start()
        try:
            for _ in range(100):
                try:urlopen(address+'/api/health',timeout=.3).close();break
                except OSError:time.sleep(.1)
            with sync_playwright() as p:
                browser=p.chromium.launch(executable_path='C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',headless=True)
                try:
                    page=browser.new_page(viewport={'width':1440,'height':1000});errors=[]
                    page.on('pageerror',lambda e:errors.append(str(e)))
                    page.goto(address+'/student')
                    def login(identifier='S1003',secret=password):
                        page.locator('#student-username').fill(identifier);page.locator('#student-password').fill(secret)
                        page.get_by_role('button',name='Sign in',exact=True).click()
                    login('P002')
                    expect(page.locator('#student-login-error')).to_contain_text('for student accounts')
                    login()
                    expect(page.locator('#workspace')).to_be_visible()
                    expect(page.locator('#student-content')).to_contain_text('Active courses')
                    expect(page.locator('#student-content')).to_contain_text('Java Programming')
                    assert page.evaluate('Object.keys(localStorage).length+Object.keys(sessionStorage).length')==0
                    page.screenshot(path=str(ARTIFACTS/'student-today-desktop.png'),full_page=False)
                    page.locator('[data-student-view="courses"]').click()
                    expect(page.locator('#student-content')).to_contain_text('Demo Java Professor')
                    page.get_by_role('link',name='Java Programming (Demo)',exact=True).click()
                    expect(page.locator('#student-content')).to_contain_text('P002')
                    expect(page.locator('#student-content')).to_contain_text('Attendance history')
                    for link in page.locator('#student-history-list a[href^="#course-"]').all():assert link.inner_text()=='DEMO-JAVA201'
                    page.locator('[data-student-view="attendance"]').click()
                    page.locator('#student-attendance-filters select[name="course"]').select_option(str(java))
                    page.locator('#student-history-list a[href="#course-'+str(java)+'"]').first.click()
                    expect(page.locator('#student-title')).to_have_text('Java Programming (Demo)')
                    expect(page.locator('#student-content .student-course-card')).to_contain_text('Demo Java Professor')
                    assert page.locator('#student-content .student-course-card').evaluate('(el)=>el.getBoundingClientRect().top < innerHeight')
                    # Clicking the same course from its own history must bring its details back into view.
                    page.locator('#student-history-list a[href="#course-'+str(java)+'"]').first.click()
                    assert page.locator('#student-title').evaluate('(el)=>el.getBoundingClientRect().top >= 0 && el.getBoundingClientRect().top < 80')
                    page.locator('#student-attendance-filters input[name="from"]').fill('2026-11-08')
                    page.locator('#student-attendance-filters input[name="to"]').fill('2026-11-08')
                    page.locator('[data-object-session="'+str(sid)+'"]').click()
                    page.locator('#student-objection-form textarea').fill('I attended class but the device did not detect my tag.')
                    page.evaluate('load(true)')
                    expect(page.locator('#student-objection-form textarea')).to_have_value('I attended class but the device did not detect my tag.')
                    page.get_by_role('button',name='Submit objection',exact=True).click()
                    expect(page.locator('#student-dialog')).not_to_be_visible()
                    expect(page.locator('#student-history-list')).to_contain_text('View pending objection')
                    page.locator('[data-student-view="objections"]').click()
                    expect(page.locator('#student-request-list')).to_contain_text('pending')
                    professor=browser.new_page();professor.on('pageerror',lambda e:errors.append(str(e)))
                    professor.goto(address)
                    professor.locator('#username').fill('P002');professor.locator('#password').fill(password)
                    professor.get_by_role('button',name='Sign in',exact=False).click()
                    expect(professor.locator('#workspace')).to_be_visible()
                    button=professor.locator('[data-view="objections"]');button.locator('xpath=ancestor::details').locator('summary').click();button.click()
                    request=professor.locator('#prof-objections tr').filter(has_text='I attended class but the device did not detect my tag.')
                    request.get_by_role('button',name='Review objection',exact=True).click()
                    professor.locator('#prof-review-reason').fill('Verified presence. Device issue confirmed.')
                    professor.get_by_role('button',name='Save review',exact=True).click()
                    expect(professor.locator('#professor-dialog')).not_to_be_visible()
                    page.locator('#student-refresh').click()
                    expect(page.locator('#student-request-list')).to_contain_text('approved')
                    expect(page.locator('#student-request-list')).to_contain_text('Verified presence. Device issue confirmed.')
                    page.locator('[data-student-view="courses"]').click()
                    page.get_by_role('link',name='Software Engineering (Demo)',exact=True).click()
                    page.locator('[data-object-session="'+str(second)+'"]').click()
                    page.locator('#student-objection-form textarea').fill('Please review the recorded late arrival.')
                    page.get_by_role('button',name='Submit objection',exact=True).click()
                    expect(page.locator('#student-dialog')).not_to_be_visible()
                    professor.locator('#refresh').click()
                    request=professor.locator('#prof-objections tr').filter(has_text='Please review the recorded late arrival.')
                    request.get_by_role('button',name='Review objection',exact=True).click()
                    professor.locator('#prof-review-decision').select_option('false')
                    professor.locator('#prof-review-reason').fill('Arrival confirmed late; attendance record retained.')
                    professor.get_by_role('button',name='Save review',exact=True).click()
                    expect(professor.locator('#professor-dialog')).not_to_be_visible()
                    page.locator('[data-student-view="objections"]').click()
                    page.locator('#student-refresh').click()
                    expect(page.locator('#student-request-list')).to_contain_text('rejected')
                    expect(page.locator('#student-request-list')).to_contain_text('Arrival confirmed late; attendance record retained.')
                    professor.close()
                    page.locator('[data-student-view="attendance"]').click()
                    page.locator('#student-attendance-filters select[name="course"]').select_option(str(java))
                    page.locator('#student-attendance-filters input[name="from"]').fill('2026-11-08')
                    page.locator('#student-attendance-filters input[name="to"]').fill('2026-11-08')
                    expect(page.locator('#student-history-list')).to_contain_text('present')
                    expect(page.locator('#student-history-list')).to_contain_text('Verified presence. Device issue confirmed.')
                    with page.expect_download() as download:page.locator('#student-download').click()
                    assert download.value.suggested_filename=='my-attendance.csv'
                    report=Path(download.value.path()).read_text(encoding='utf-8-sig')
                    assert 'DEMO-JAVA201' in report and 'DEMO-SE101' not in report
                    page.pdf(path=str(ARTIFACTS/'student-attendance.pdf'))
                    for width in [320,390,760]:
                        page.set_viewport_size({'width':width,'height':844})
                        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
                    page.set_viewport_size({'width':390,'height':844})
                    page.screenshot(path=str(ARTIFACTS/'student-attendance-mobile.png'),full_page=False)
                    page.locator('[data-student-view="courses"]').click()
                    page.screenshot(path=str(ARTIFACTS/'student-courses-mobile.png'),full_page=False)
                    page.evaluate("location.hash='course-999999'")
                    expect(page.locator('#student-content')).to_contain_text('not available to your account')
                    page.locator('[data-student-view="profile"]').click()
                    expect(page.locator('#student-content')).to_contain_text('S1003')
                    page.set_viewport_size({'width':1440,'height':1000})
                    old_token=page.evaluate('token')
                    form=page.locator('#student-change-password')
                    form.locator('[name="current_password"]').fill(password)
                    form.locator('[name="new_password"]').fill(password+'-new')
                    form.locator('[name="confirmation"]').fill(password+'-new')
                    form.get_by_role('button',name='Change password',exact=True).click()
                    expect(page.locator('#student-login')).to_be_visible()
                    assert page.request.get(address+'/api/auth/me',headers={'Authorization':'Bearer '+old_token}).status==401
                    login(secret=password+'-new')
                    expect(page.locator('#workspace')).to_be_visible()
                    page.locator('#student-logout').click();expect(page.locator('#student-login')).to_be_visible()
                    with closing(sqlite3.connect(copy)) as c:
                        c.execute('INSERT INTO account_security(user_id,must_change_password) VALUES(?,1) ON CONFLICT(user_id) DO UPDATE SET must_change_password=1',(student,))
                        c.commit()
                    login(secret=password+'-new')
                    expect(page.locator('#required-password-dialog')).to_be_visible()
                    page.locator('#reset-current').fill(password+'-new')
                    page.locator('#reset-new').fill(password+'-changed')
                    page.locator('#reset-confirm').fill(password+'-changed')
                    page.get_by_role('button',name='Change password',exact=True).click()
                    expect(page.locator('#required-password-dialog')).not_to_be_visible()
                    expect(page.locator('#student-login')).to_be_visible()
                    login(secret=password+'-changed')
                    expect(page.locator('#workspace')).to_be_visible()
                    assert not errors,errors
                    print('Student browser checks passed: role restriction, courses, personal attendance, objections and professor response, filters, CSV/PDF, mobile layout, password change, logout.')
                finally:browser.close()
        finally:server.should_exit=True;thread.join(timeout=10)

if __name__=='__main__':main()
