"""Browser checks against a temporary copy of the real database, never the live data."""
from contextlib import closing
import json
import os
from pathlib import Path
import secrets
import socket
import sqlite3
import threading
import uvicorn
import tempfile
import time
from urllib.request import urlopen, Request
from urllib.error import HTTPError, URLError

from playwright.sync_api import sync_playwright, expect
from app import create_app
from auth import set_account_password
from db import open_database

ROOT = Path(__file__).resolve().parent
ARTIFACTS = ROOT / "test-artifacts"
EDGE = Path("C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe")

def professor_nav(page,view):
    button=page.locator('#professor-navigation [data-view="'+view+'"]')
    group=button.locator('xpath=ancestor::details')
    if group.count() and not group.evaluate('(element)=>element.open'):
        group.locator('summary').click()
    button.click()

def main():
    ARTIFACTS.mkdir(exist_ok=True)
    if not EDGE.is_file():
        raise SystemExit("Microsoft Edge is required for this browser check.")
    with tempfile.TemporaryDirectory(prefix="classroom-ui-") as directory:
        copy = Path(directory) / "attendance.db"
        with closing(sqlite3.connect(copy)) as destination:
            with open_database() as source:
                source.backup(destination)
        with closing(sqlite3.connect(copy)) as connection:
            connection.execute("UPDATE class_sessions SET status='COMPLETED' WHERE status='ACTIVE'")
            joy_id = connection.execute("SELECT user_id FROM users WHERE university_id = 'S1003'").fetchone()[0]
            connection.execute("DELETE FROM enrollments WHERE student_id = ? AND course_id = 1", (joy_id,))
            connection.commit()
        password = secrets.token_urlsafe(24)
        set_account_password(copy, "P001", password)
        set_account_password(copy, "S1003", password)
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
        address = f"http://127.0.0.1:{port}"
        server = uvicorn.Server(uvicorn.Config(create_app(copy), host="127.0.0.1", port=port, log_level="warning"))
        thread = threading.Thread(target=server.run, daemon=True)
        thread.start()
        try:
            for _ in range(100):
                if not thread.is_alive():
                    raise RuntimeError("Test server stopped.")
                try:
                    urlopen(address + "/api/health", timeout=0.3).close()
                    break
                except (URLError, TimeoutError):
                    time.sleep(0.1)
            else:
                raise RuntimeError("Test server did not start.")
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(executable_path=str(EDGE), headless=True)
                try:
                    page = browser.new_page(viewport={"width": 1440, "height": 1000})
                    errors = []
                    page.on("pageerror", lambda error: errors.append(str(error)))
                    page.goto(address)
                    expect(page.get_by_role("heading", name="Your classroom starts here.")).to_be_visible()
                    page.screenshot(path=str(ARTIFACTS / "frontend-login.png"), full_page=True)

                    def login(username, secret=password):
                        page.locator("#username").fill(username)
                        page.locator("#password").fill(secret)
                        page.get_by_role("button", name="Sign in", exact=False).click()

                    login("P001", "wrong-test-password")
                    expect(page.locator("#login-error")).to_contain_text("Incorrect university ID or password")
                    login("S1003")
                    expect(page.locator("#login-error")).to_contain_text("for professors and administrators")
                    login("P001")
                    expect(page.locator("#workspace")).to_be_visible()
                    expect(page.locator("#stat-total")).not_to_have_text("—")
                    expect(page.locator("#loading")).to_be_hidden()
                    expect(page.locator('#professor-view')).to_contain_text('Assigned courses')
                    expect(page.locator('#professor-view')).to_contain_text('Today /')

                    assert page.evaluate("Object.keys(localStorage).length") == 0
                    assert page.evaluate("Object.keys(sessionStorage).length") == 0
                    page.screenshot(path=str(ARTIFACTS / "frontend-dashboard.png"), full_page=True)
                    page.set_viewport_size({"width": 390, "height": 844})
                    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 1")
                    expect(page.get_by_role("button", name="Class sessions", exact=True)).to_be_visible()
                    page.screenshot(path=str(ARTIFACTS / "frontend-mobile.png"), full_page=True)
                    page.set_viewport_size({"width": 1440, "height": 1000})

                    professor_nav(page,'students')
                    page.get_by_role("button", name="Enroll student", exact=False).first.click()
                    page.locator("#student-id").fill("not-a-real-student")
                    page.locator("#enroll-form").get_by_role("button", name="Enroll student", exact=True).click()
                    expect(page.locator("#enroll-form .form-error")).to_contain_text("Active student not found")
                    page.locator("#student-id").fill("S1003")
                    page.locator("#enroll-form").get_by_role("button", name="Enroll student", exact=True).click()
                    expect(page.locator("#enroll-dialog")).not_to_be_visible()
                    expect(page.locator("#notice")).to_have_text("Student enrolled successfully.")
                    page.locator("#roster-search").fill("S1003")
                    expect(page.locator("#roster-body tr")).to_have_count(1)
                    expect(page.locator("#roster-body")).to_contain_text("Demo Student Three")
                    page.locator("#roster-body").get_by_role("button", name="Demo Student Three", exact=True).click()
                    expect(page.locator("#history-title")).to_have_text("Demo Student Three")
                    expect(page.locator("#history-content")).to_contain_text("No attendance history")
                    page.get_by_role("button", name="Close student history", exact=True).click()

                    page.on("dialog", lambda dialog: dialog.accept())
                    page.locator("#roster-body").get_by_role("button", name="Drop enrollment").click()
                    expect(page.locator("#roster-body").get_by_role("button", name="Reinstate")).to_be_visible()
                    page.locator("#roster-body").get_by_role("button", name="Reinstate").click()
                    expect(page.locator("#roster-body").get_by_role("button", name="Drop enrollment")).to_be_visible()

                    page.get_by_role("button", name="New session", exact=False).click()
                    page.locator("#session-date").fill("2099-06-03")
                    page.locator("#session-form").get_by_role("button", name="Create session").click()
                    expect(page.locator("#notice")).to_contain_text("Session created.")
                    row = page.locator("#sessions-body tr").filter(has_text="3 Jun 2099")
                    expect(row).to_contain_text("scheduled")
                    page.get_by_role("button", name="New session", exact=False).click()
                    page.locator("#session-date").fill("2099-06-03")
                    page.locator("#session-form").get_by_role("button", name="Create session").click()
                    expect(page.locator("#session-form .form-error")).to_contain_text("already exists")
                    page.locator("#session-form").get_by_role("button", name="Cancel", exact=True).click()
                    row.get_by_role("button", name="Start", exact=True).click()
                    expect(row).to_contain_text("active")
                    row.get_by_role("button", name="Attendance", exact=True).click()
                    page.locator("#attendance-search").fill("S1001")
                    expect(page.locator('#checkin-window')).to_contain_text('09:50')
                    expect(page.locator('#checkin-window')).to_contain_text('10:20')
                    live_student=page.evaluate("state.report.data.find(row=>row.university_id==='S1002').student_id")
                    page.locator('#manual-reason').fill('Unsaved draft should survive a live poll.')
                    page.evaluate("async id=>{await api('/sessions/'+state.sessionId+'/students/'+id+'/decision',{method:'PUT',body:{status:'PRESENT',reason:'Browser live refresh verification.'}});await refreshLiveAttendance();}",live_student)
                    expect(page.locator('#manual-reason')).to_have_value('Unsaved draft should survive a live poll.')
                    page.locator('#attendance-heading').click()
                    page.evaluate('refreshLiveAttendance()')
                    expect(page.locator('#live-status')).to_contain_text('Updated')
                    assert page.evaluate("state.report.data.find(row=>row.university_id==='S1002').status")=="PRESENT"

                    movement_row = page.locator("#attendance-body tr")
                    movement_row.get_by_role("button", name="Record first entry", exact=True).click()
                    expect(movement_row).to_contain_text("First entry")
                    movement_row.get_by_role("button", name="Record temporary exit", exact=True).click()
                    expect(movement_row).to_contain_text("Temporary exit")
                    movement_row.get_by_role("button", name="Record re-entry", exact=True).click()
                    expect(movement_row).to_contain_text("Re-entry")
                    manual_student=page.locator('#manual-student option').filter(has_text='S1001').get_attribute('value')
                    original_entry=movement_row.locator('.time-cell').first.inner_text()
                    page.locator('#manual-student').select_option(manual_student)
                    page.locator('#manual-status').select_option('LATE')
                    page.locator('#manual-reason').fill('Professor confirmed a late arrival in browser test.')
                    page.get_by_role('button',name='Save manual attendance',exact=True).click()
                    expect(page.locator('#notice')).to_have_text('Manual attendance saved.')
                    expect(movement_row.locator('.badge')).to_have_text('late')
                    assert movement_row.locator('.time-cell').first.inner_text()==original_entry

                    movement_row.get_by_role("button", name="Record temporary exit", exact=True).click()
                    expect(movement_row).to_contain_text("Temporary exit")
                    professor_nav(page,'sessions')
                    row.get_by_role("button", name="Close session", exact=True).click()
                    expect(row).to_contain_text("completed")
                    row.get_by_role("button", name="Attendance", exact=True).click()
                    expect(movement_row).to_contain_text("Final exit")
                    movement_row.locator("summary").click()
                    expect(movement_row.locator(".movement-history li")).to_have_count(4)
                    movement_row.get_by_role("button", name="Demo Student One", exact=True).click()
                    expect(page.locator("#history-title")).to_have_text("Demo Student One")
                    expect(page.locator("#history-content")).to_contain_text("Final exit")
                    expect(page.locator("#history-content button[data-action='movement']")).to_have_count(0)
                    page.screenshot(path=str(ARTIFACTS / "student-history.png"), full_page=True)
                    page.set_viewport_size({"width":390,"height":844})
                    assert page.locator("#student-history-dialog").evaluate("el => el.getBoundingClientRect().right <= innerWidth")
                    page.get_by_role("button", name="Close student history", exact=True).click()
                    page.set_viewport_size({"width":1440,"height":1000})

                    page.screenshot(path=str(ARTIFACTS / "movement-history.png"), full_page=True)
                    professor_nav(page,'sessions')
                    expect(row).to_contain_text("completed")
                    row.get_by_role("button", name="Attendance", exact=True).click()
                    expect(page.locator("#attendance-view")).to_be_visible()
                    page.locator("#attendance-search").fill("S1003")
                    expect(page.locator("#attendance-body tr")).to_have_count(1)
                    expect(page.locator("#attendance-body")).to_contain_text("absent")
                    expect(page.locator("#attendance-body")).to_contain_text("Inferred")
                    manual_student=page.locator('#manual-student option').filter(has_text='S1003').get_attribute('value')
                    page.locator('#manual-student').select_option(manual_student)
                    page.locator('#manual-status').select_option('EXCUSED')
                    page.locator('#manual-reason').fill('Professor approved an excused absence.')
                    page.get_by_role('button',name='Save manual attendance',exact=True).click()
                    expect(page.locator('#notice')).to_have_text('Manual attendance saved.')
                    expect(page.locator('#attendance-body')).to_contain_text('excused')
                    expect(page.locator('#attendance-body')).to_contain_text('Recorded')
                    page.set_viewport_size({'width':390,'height':844})
                    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth + 1')
                    page.screenshot(path=str(ARTIFACTS/'professor-manual-attendance.png'),full_page=False)
                    page.set_viewport_size({'width':1440,'height':1000})


                    page.get_by_role("button", name="New session", exact=False).click()
                    page.locator("#session-date").fill("2099-06-04")
                    page.locator("#session-form").get_by_role("button", name="Create session").click()
                    expect(page.locator("#notice")).to_contain_text("Session created.")
                    row = page.locator("#sessions-body tr").filter(has_text="4 Jun 2099")
                    row.get_by_role("button", name="Cancel", exact=True).click()
                    expect(row).to_contain_text("cancelled")


                    page.evaluate("async()=>{await api('/sessions',{method:'POST',body:{course_id:state.courseId,classroom_id:state.rooms[0].classroom_id,session_date:seoulDate(),start_time:'23:00',end_time:'23:30'}});await loadAll();}")
                    professor_nav(page,'overview')
                    today_row=page.locator('#professor-view tr').filter(has_text='23:00 - 23:30')
                    today_row.get_by_role('button',name='Start meeting',exact=True).click()
                    expect(today_row).to_contain_text('active')
                    today_row.get_by_role('button',name='View attendance',exact=True).click()
                    expect(page.locator('#attendance-view')).to_be_visible()
                    professor_nav(page,'overview')
                    today_row.get_by_role('button',name='Close meeting',exact=True).click()
                    expect(today_row).to_contain_text('completed')
                    professor_nav(page,'courses')
                    expect(page.locator('#professor-view')).to_contain_text('Embedded Systems Lab')
                    page.locator('#professor-view a[href^="#prof-course-"]').filter(has_text='Embedded Systems Lab').click()
                    expect(page.locator('#professor-view')).to_contain_text('Course students')
                    page.locator('#prof-course-search').fill('S1003')
                    page.locator('#prof-course-roster').get_by_role('button',name='Demo Student Three',exact=True).click()
                    expect(page.locator('#history-content')).to_contain_text('Embedded Systems Lab')
                    page.get_by_role('button',name='Close student history',exact=True).click()
                    student_page=browser.new_page()
                    student_page.goto(address+'/corrections')
                    student_page.locator('#correction-username').fill('S1003')
                    student_page.locator('#correction-password').fill(password)
                    student_page.get_by_role('button',name='Sign in',exact=True).click()
                    meeting_option=student_page.locator('#new-correction option').filter(has_text='2099-06-03')
                    student_page.locator('#new-correction select[name="session_id"]').select_option(meeting_option.get_attribute('value'))
                    student_page.locator('#new-correction select[name="requested_status"]').select_option('PRESENT')
                    student_page.locator('#new-correction textarea').fill('Present in classroom but device missed the signal.')
                    student_page.get_by_role('button',name='Submit request',exact=True).click()
                    expect(student_page.locator('#correction-list')).to_contain_text('Present in classroom but device missed the signal.')
                    page.get_by_role('button',name='Refresh',exact=False).click()
                    expect(page.locator('#objection-count')).not_to_have_text('0')
                    professor_nav(page,'objections')
                    request_row=page.locator('#prof-objections tr').filter(has_text='Present in classroom but device missed the signal.')
                    request_row.get_by_role('button',name='Review objection',exact=True).click()
                    page.locator('#prof-review-reason').fill('Verified classroom presence; attendance corrected.')
                    page.get_by_role('button',name='Save review',exact=True).click()
                    expect(page.locator('#professor-dialog')).not_to_be_visible()
                    page.locator('#prof-objection-filter').select_option('APPROVED')
                    expect(page.locator('#prof-objections')).to_contain_text('Verified classroom presence; attendance corrected.')
                    student_page.get_by_role('button',name='Refresh',exact=True).click()
                    expect(student_page.locator('#correction-list')).to_contain_text('APPROVED')
                    student_page.close()
                    professor_nav(page,'exports')
                    page.locator('#prof-export-from').fill('2099-06-03')
                    page.locator('#prof-export-to').fill('2099-06-03')
                    with page.expect_download() as download:
                        page.get_by_role('button',name='Download CSV',exact=True).click()
                    assert download.value.suggested_filename=='course-attendance.csv'
                    page.get_by_role('button',name='Preview / save PDF',exact=True).click()
                    expect(page.locator('#prof-export-preview')).to_contain_text('Course attendance report')
                    page.pdf(path=str(ARTIFACTS/'professor-course-report.pdf'))
                    page.set_viewport_size({'width':390,'height':844})
                    professor_nav(page,'courses')
                    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
                    page.screenshot(path=str(ARTIFACTS/'professor-courses-mobile.png'),full_page=False)
                    professor_nav(page,'overview')
                    page.screenshot(path=str(ARTIFACTS/'professor-today-mobile.png'),full_page=False)
                    page.set_viewport_size({'width':1440,'height':1000})
                    page.screenshot(path=str(ARTIFACTS/'professor-today-desktop.png'),full_page=False)
                    token = page.evaluate("state.token")
                    page.get_by_role("button", name="Sign out", exact=True).click()
                    expect(page.locator("#login-screen")).to_be_visible()
                    # Wait for server-side logout to finish.
                    for _ in range(30):
                        try:
                            urlopen(Request(address + "/api/auth/me", headers={"Authorization": "Bearer " + token}), timeout=1).close()
                        except HTTPError as error:
                            assert error.code == 401
                            break
                        time.sleep(0.1)
                    else:
                        raise AssertionError("Logout did not revoke the token.")
                    login("P001")
                    expect(page.locator("#workspace")).to_be_visible()
                    expect(page.locator("#loading")).to_be_hidden()
                    with open_database(copy, write=True) as connection:
                        connection.execute("DELETE FROM auth_sessions")
                    # Live polling may detect revocation before a manual refresh.
                    page.evaluate('state.token ? loadAll() : null')
                    expect(page.locator("#login-screen")).to_be_visible()
                    expect(page.locator("#login-error")).to_contain_text("login expired")
                    assert not errors, errors
                    print(json.dumps({"browser": "Microsoft Edge", "checks": [
                        "login errors", "student account blocked from professor workspace",
                        "professor login", "today overview and quick-start meeting", "course/student navigation", "draft-safe live attendance", "check-in window display", "integrated objection review", "professor CSV/PDF reports", "dashboard data", "no tokens in browser storage",
                        "mobile layout", "enrollment validation", "enroll/drop/reinstate",
                        "create session", "duplicate booking error", "start/close/cancel",
                        "attendance search", "logout revocation", "expired-session handling", "no JavaScript runtime errors"],
                        "result": "passed", "database": "temporary copy only"}, indent=2))
                finally:
                    browser.close()
        finally:
            server.should_exit = True
            thread.join(timeout=10)
            if thread.is_alive():
                raise RuntimeError("Test server did not stop.")

if __name__ == "__main__":
    main()
