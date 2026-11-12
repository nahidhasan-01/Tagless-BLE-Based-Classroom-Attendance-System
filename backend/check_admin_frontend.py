"""Exercise admin screens using a temporary database copy and installed Edge."""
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
from playwright.sync_api import sync_playwright, expect
from app import create_app
from create_admin import create_first_admin
from auth import set_account_password
from db import database_path

ROOT=Path(__file__).resolve().parent

def navigate(page,name):
    button=page.locator('#navigation [data-view]').filter(has_text=__import__('re').compile('^'+__import__('re').escape(name)+'$'))
    group=button.locator('xpath=ancestor::details')
    if group.count() and not group.evaluate('(element)=>element.open'):
        group.locator('summary').click()
    button.click()

def main():
    with tempfile.TemporaryDirectory(prefix='admin-ui-') as directory:
        copy=Path(directory)/'test.db'
        with closing(sqlite3.connect(database_path())) as source, closing(sqlite3.connect(copy)) as dest:
            source.backup(dest)
        with closing(sqlite3.connect(copy)) as c:
            c.execute("UPDATE users SET is_active=0 WHERE role='ADMIN'")
            c.execute("UPDATE class_sessions SET status='COMPLETED' WHERE status='ACTIVE'")
            c.commit()
        password=secrets.token_urlsafe(24)
        create_first_admin(copy,'ADMIN_UI','UI Administrator',password)
        set_account_password(copy,'S1003',password)
        set_account_password(copy,'P001',password)
        with socket.socket() as probe:
            probe.bind(('127.0.0.1',0)); port=probe.getsockname()[1]
        server=uvicorn.Server(uvicorn.Config(create_app(copy),host='127.0.0.1',port=port,log_level='warning'))
        thread=threading.Thread(target=server.run,daemon=True); thread.start()
        address=f'http://127.0.0.1:{port}'
        try:
            for _ in range(100):
                try:
                    urlopen(address+'/api/health',timeout=.3).close(); break
                except OSError: time.sleep(.1)
            with sync_playwright() as p:
                browser=p.chromium.launch(executable_path='C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',headless=True)
                page=browser.new_page(viewport={'width':1440,'height':1000})
                errors=[];page.on('pageerror',lambda e: errors.append(str(e)))
                page.goto(address+'/admin')
                page.locator('#username').fill('ADMIN_UI');page.locator('#password').fill(password)
                page.get_by_role('button',name='Sign in',exact=True).click()
                expect(page.locator('#overview .stat-card')).to_have_count(8)
                navigate(page,'Accounts')
                expect(page.locator('#notice')).to_be_hidden()
                page.locator('#create').click()
                page.locator('#field-university_id').fill('UI_STUDENT');page.locator('#field-full_name').fill('UI Student')
                page.locator('#field-password').fill(password);page.locator('#save').click()
                expect(page.locator('#editor')).not_to_be_visible()
                page.locator('#search').fill('UI_STUDENT');expect(page.locator('#body tr')).to_have_count(1)
                page.get_by_role('button',name='Edit',exact=True).click()
                page.locator('#field-full_name').fill('Updated Student');page.locator('#save').click()
                expect(page.locator('#editor')).not_to_be_visible()
                page.locator('#search').fill('UI_STUDENT');expect(page.locator('#body')).to_contain_text('Updated Student')
                page.locator('#search').fill('S1003')
                page.locator('#body a[href^="#account-"]').click()
                expect(page.locator('#portal-controls')).to_contain_text('Active courses')
                expect(page.locator('#portal-controls')).to_contain_text('Courses')
                account_course=page.locator('#portal-controls a[href*="-course-"]').first
                if account_course.count():
                    selected_code=account_course.locator('xpath=ancestor::tr').locator('td').first.inner_text()
                    account_course.click()
                    expect(page.locator('#description')).to_contain_text('Course attendance history')
                    expect(page.locator('#portal-controls')).to_contain_text('History covers only the selected course.')
                    for cell in page.locator('#portal-controls tbody tr td:first-child a').all():
                        assert cell.inner_text()==selected_code
                    page.get_by_role('link',name='Back to account courses').click()
                    expect(page.locator('#portal-controls')).to_contain_text('Active courses')
                page.get_by_role('link',name='Back to accounts',exact=True).click()
                expect(page.locator('#records')).to_be_visible()
                for name in ['Courses','Classrooms','Devices','Audit history']:
                    navigate(page,name)
                    expect(page.locator('#notice')).to_be_hidden()
                    expect(page.locator('#table-title')).to_have_text(name)
                expect(page.locator('#body')).to_contain_text('CREATE')
                navigate(page,'Courses')
                expect(page.locator('#notice')).to_be_hidden()
                expect(page.locator('a[data-course-detail]').first).to_have_attribute('href', __import__('re').compile(r'#course-[0-9]+'))
                page.locator('a[data-course-detail]').first.click()
                expect(page.locator('#portal-controls')).to_contain_text('Professor ID')
                expect(page.locator('#portal-controls')).to_contain_text('Student roster')
                expect(page.locator('#portal-controls')).to_contain_text('Semester')
                student_link=page.locator('#portal-controls a[href^="#student-"]').first
                if student_link.count():
                    student_name=student_link.inner_text()
                    student_link.click()
                    expect(page.locator('#title')).to_have_text(student_name)
                    expect(page.locator('#portal-controls')).to_contain_text('Attendance history')
                    expect(page.locator('#portal-controls')).to_contain_text('Attendance rate')
                    expect(page.locator('#portal-controls')).to_contain_text('Late attended')
                    expect(page.locator('#portal-controls')).to_contain_text('Absent by professor')
                    decision=page.locator('[data-decision-session]').first
                    if decision.count():
                        decision.click()
                        page.locator('#decision-status').select_option('ABSENT')
                        page.locator('#decision-cheating').check()
                        page.locator('#decision-reason').fill('Test-only concern pending review.')
                        page.get_by_role('button',name='Save decision',exact=True).click()
                        expect(page.locator('#control-dialog')).not_to_be_visible()
                        expect(page.locator('#portal-controls')).to_contain_text('Test-only concern pending review.')
                        expect(page.locator('#portal-controls')).to_contain_text('Flagged')
                    page.locator('#portal-controls > a[href^="#course-"]').click()
                    expect(page.locator('#portal-controls')).to_contain_text('Student roster')
                page.get_by_role('link',name='Back to courses').click()
                expect(page.locator('#records')).to_be_visible()
                navigate(page,'Professors')
                expect(page.locator('#people-table')).to_contain_text('P001')
                navigate(page,'Students')
                page.locator('#people-search').fill('UI_STUDENT')
                expect(page.locator('#people-table tbody tr')).to_have_count(1)
                page.get_by_role('button',name='Attendance history',exact=True).click()
                expect(page.locator('#control-dialog')).to_be_visible()
                expect(page.locator('#control-content')).to_contain_text('No records')
                page.locator('#control-close').click()
                navigate(page,'Enrollment')
                expect(page.locator('#enroll-id')).to_be_visible()
                page.locator('#enroll-id').select_option('UI_STUDENT')
                page.get_by_role('button',name='Enroll student',exact=True).click()
                expect(page.locator('#control-data')).to_contain_text('Updated Student')
                page.on('dialog',lambda dialog: dialog.accept())
                student_row=page.locator('#control-data tr').filter(has_text='UI_STUDENT')
                student_row.get_by_role('button',name='Drop enrollment').click()
                expect(student_row).to_contain_text('DROPPED')
                student_row.get_by_role('button',name='Reinstate').click()
                expect(student_row).to_contain_text('ACTIVE')
                navigate(page,'Class sessions')
                page.get_by_role('button',name='New session',exact=True).click()
                page.locator('#meeting-date').fill('2099-11-06')
                page.get_by_role('button',name='Create session',exact=True).click()
                expect(page.locator('#control-dialog')).not_to_be_visible()
                meeting=page.locator('#control-data tr').filter(has_text='2099-11-06')
                meeting.get_by_role('button',name='Start',exact=True).click()
                expect(meeting).to_contain_text('ACTIVE')
                meeting.get_by_role('button',name='Close',exact=True).click()
                expect(meeting).to_contain_text('COMPLETED')
                navigate(page,'Attendance reports')
                page.locator('#control-data tr').filter(has_text='2099-11-06').get_by_role('button',name='Attendance',exact=True).click()
                expect(page.locator('#control-content')).to_contain_text('UI_STUDENT')
                expect(page.locator('#control-content')).to_contain_text('Inferred')
                page.locator('#control-close').click()
                navigate(page,'Semesters')
                page.locator('#term-form input[name="name"]').fill('Browser QA')
                page.locator('#term-form input[name="academic_year"]').fill('2099')
                page.get_by_role('button',name='Add semester',exact=True).click()
                term_row=page.locator('#portal-controls tr').filter(has_text='Browser QA')
                term_row.get_by_role('button',name='Archive',exact=True).click()
                expect(term_row).to_contain_text('Archived')
                term_row.get_by_role('button',name='Restore',exact=True).click()
                expect(term_row).to_contain_text('Open')
                navigate(page,'Bulk tools')
                page.locator('#account-csv').set_input_files({'name':'accounts.csv','mimeType':'text/csv','buffer':('university_id,full_name,role,password\nBROWSER_IMPORT,Imported Student,STUDENT,'+password+'\n').encode()})
                expect(page.locator('#import-preview')).to_contain_text('Imported Student')
                page.locator('#import-accounts').click()
                expect(page.locator('#notice')).to_contain_text('accounts imported')
                page.locator('#bulk-enrollment-form select').select_option(index=1)
                page.locator('#bulk-enrollment-form textarea').fill('BROWSER_IMPORT')
                page.get_by_role('button',name='Enroll listed students',exact=True).click()
                expect(page.locator('#notice')).to_contain_text('1 students enrolled')
                student_page=browser.new_page()
                student_page.on('pageerror',lambda error: errors.append(str(error)))
                student_page.goto(address+'/corrections')
                student_page.locator('#correction-username').fill('BROWSER_IMPORT')
                student_page.locator('#correction-password').fill(password)
                student_page.get_by_role('button',name='Sign in',exact=True).click()
                expect(student_page.locator('#required-password-dialog')).to_be_visible()
                student_page.locator('#reset-current').fill(password)
                student_page.locator('#reset-new').fill(password+'-new')
                student_page.locator('#reset-confirm').fill(password+'-new')
                student_page.get_by_role('button',name='Change password',exact=True).click()
                expect(student_page.locator('#required-password-dialog')).not_to_be_visible()
                student_page.locator('#correction-username').fill('S1003')
                student_page.locator('#correction-password').fill(password)
                student_page.get_by_role('button',name='Sign in',exact=True).click()
                expect(student_page.locator('#new-correction')).to_be_visible()
                student_page.locator('#new-correction select[name="session_id"]').select_option(index=1)
                student_page.locator('#new-correction select[name="requested_status"]').select_option('EXCUSED')
                student_page.locator('#new-correction textarea').fill('Browser-only correction request.')
                student_page.get_by_role('button',name='Submit request',exact=True).click()
                expect(student_page.locator('#correction-list')).to_contain_text('Browser-only correction request.')
                navigate(page,'Correction requests')
                request_row=page.locator('#request-list tr').filter(has_text='Browser-only correction request.')
                request_row.get_by_role('button',name='Review request',exact=True).click()
                page.locator('#review-request-form textarea').fill('Browser test reviewed evidence.')
                page.get_by_role('button',name='Save review',exact=True).click()
                expect(request_row).to_contain_text('APPROVED')
                student_page.get_by_role('button',name='Refresh',exact=True).click()
                expect(student_page.locator('#correction-list')).to_contain_text('APPROVED')
                student_page.close()
                navigate(page,'Report exports')
                with page.expect_download() as download:
                    page.get_by_role('button',name='Download CSV',exact=True).click()
                assert download.value.suggested_filename=='attendance-report.csv'
                page.get_by_role('button',name='Preview / save PDF',exact=True).click()
                expect(page.locator('#export-preview')).to_contain_text('Attendance report')
                expect(page.locator('#export-preview')).to_contain_text('University ID')
                page.pdf(path=str(ROOT/'test-artifacts'/'admin-report.pdf'))
                navigate(page,'Account security')
                page.locator('#security-search').fill('BROWSER_IMPORT')
                expect(page.locator('#security-list tbody tr')).to_have_count(1)
                page.get_by_role('button',name='Revoke sessions',exact=True).click()
                expect(page.locator('#notice')).to_contain_text('sessions revoked')
                navigate(page,'Device monitoring')
                expect(page.locator('#portal-controls')).to_contain_text('Last stored detection')
                expect(page.locator('#portal-controls')).to_contain_text('Signal activity')
                navigate(page,'Overview')
                expect(page.locator('#overview .stat-card')).to_have_count(8)
                artifacts=ROOT/'test-artifacts';artifacts.mkdir(exist_ok=True)
                page.screenshot(path=str(artifacts/'admin-overview.png'),full_page=True)
                page.set_viewport_size({'width':390,'height':844})
                assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
                navigate(page,'Accounts')
                expect(page.locator('#body tr').first).to_be_visible()
                expect(page.locator('#body tr').first.locator('.mobile-details-button')).to_be_visible()
                disclosure=page.locator('#body tr').first.locator('.mobile-details-button')
                disclosure.focus()
                page.keyboard.press('Enter')
                expect(disclosure).to_have_attribute('aria-expanded','true')
                expect(page.locator('#body tr').first.locator('.secondary-cell').first).to_be_visible()
                disclosure.click()
                expect(disclosure).to_have_attribute('aria-expanded','false')
                assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
                page.screenshot(path=str(artifacts/'admin-accounts-mobile.png'),full_page=False)
                navigate(page,'Courses')
                expect(page.locator('#body a[data-course-detail]').first).to_be_visible()
                page.locator('#body a[data-course-detail]').last.click()
                expect(page.locator('#portal-controls')).to_contain_text('Student roster')
                assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
                page.screenshot(path=str(artifacts/'admin-course-mobile.png'),full_page=False)
                student=page.locator('#portal-controls a[href^="#student-"]').first
                if student.count():
                    student.click()
                    expect(page.locator('#portal-controls')).to_contain_text('Attendance history')
                    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
                    page.screenshot(path=str(artifacts/'admin-student-mobile.png'),full_page=False)
                    for width in [320,360,760]:
                        page.set_viewport_size({'width':width,'height':844})
                        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
                page.set_viewport_size({'width':1440,'height':1000})
                navigate(page,'Accounts')
                expect(page.locator('#body tr').first.locator('.mobile-details-button')).not_to_be_visible()
                expect(page.locator('#body tr').first.locator('.secondary-cell').first).to_be_visible()
                page.screenshot(path=str(artifacts/'admin-accounts-desktop.png'),full_page=False)
                page.locator('#logout').click();expect(page.locator('#login')).to_be_visible()
                assert not errors, errors
                browser.close()
                print('Admin browser checks passed: login, account creation/edit, navigation, professor/student views, enrollment/drop/reinstate, session creation/start/close, attendance reports, audit, responsive layout, logout.')
        finally:
            server.should_exit=True;thread.join(timeout=10)

if __name__=='__main__':main()
