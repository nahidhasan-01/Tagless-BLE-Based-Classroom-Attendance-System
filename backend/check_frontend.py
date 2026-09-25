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

def main():
    ARTIFACTS.mkdir(exist_ok=True)
    if not EDGE.is_file():
        raise SystemExit("Microsoft Edge is required for this browser check.")
    with tempfile.TemporaryDirectory(prefix="classroom-ui-") as directory:
        copy = Path(directory) / "attendance.db"
        destination = sqlite3.connect(copy)
        with open_database() as source:
            source.backup(destination)
        destination.close()
        with closing(sqlite3.connect(copy)) as connection:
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
                    assert page.evaluate("Object.keys(localStorage).length") == 0
                    assert page.evaluate("Object.keys(sessionStorage).length") == 0
                    page.screenshot(path=str(ARTIFACTS / "frontend-dashboard.png"), full_page=True)
                    page.set_viewport_size({"width": 390, "height": 844})
                    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 1")
                    expect(page.get_by_role("button", name="Class sessions", exact=True)).to_be_visible()
                    page.screenshot(path=str(ARTIFACTS / "frontend-mobile.png"), full_page=True)
                    page.set_viewport_size({"width": 1440, "height": 1000})

                    page.get_by_role("button", name="Students", exact=True).click()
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
                    expect(page.locator("#history-content")).to_contain_text("Embedded Systems Lab")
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
                    movement_row = page.locator("#attendance-body tr")
                    movement_row.get_by_role("button", name="Record first entry", exact=True).click()
                    expect(movement_row).to_contain_text("First entry")
                    movement_row.get_by_role("button", name="Record temporary exit", exact=True).click()
                    expect(movement_row).to_contain_text("Temporary exit")
                    movement_row.get_by_role("button", name="Record re-entry", exact=True).click()
                    expect(movement_row).to_contain_text("Re-entry")
                    movement_row.get_by_role("button", name="Record temporary exit", exact=True).click()
                    expect(movement_row).to_contain_text("Temporary exit")
                    page.get_by_role("button", name="Class sessions", exact=True).click()
                    row.get_by_role("button", name="Close session", exact=True).click()
                    expect(row).to_contain_text("completed")
                    row.get_by_role("button", name="Attendance", exact=True).click()
                    expect(movement_row).to_contain_text("Final exit")
                    movement_row.locator("summary").click()
                    expect(movement_row.locator(".movement-history li")).to_have_count(4)
                    movement_row.get_by_role("button", name="Kim Min-jun", exact=True).click()
                    expect(page.locator("#history-title")).to_have_text("Kim Min-jun")
                    expect(page.locator("#history-content")).to_contain_text("Final exit")
                    expect(page.locator("#history-content button[data-action='movement']")).to_have_count(0)
                    page.screenshot(path=str(ARTIFACTS / "student-history.png"), full_page=True)
                    page.set_viewport_size({"width":390,"height":844})
                    assert page.locator("#student-history-dialog").evaluate("el => el.getBoundingClientRect().right <= innerWidth")
                    page.get_by_role("button", name="Close student history", exact=True).click()
                    page.set_viewport_size({"width":1440,"height":1000})

                    page.screenshot(path=str(ARTIFACTS / "movement-history.png"), full_page=True)
                    page.get_by_role("button", name="Class sessions", exact=True).click()
                    expect(row).to_contain_text("completed")
                    row.get_by_role("button", name="Attendance", exact=True).click()
                    expect(page.locator("#attendance-view")).to_be_visible()
                    page.locator("#attendance-search").fill("S1003")
                    expect(page.locator("#attendance-body tr")).to_have_count(1)
                    expect(page.locator("#attendance-body")).to_contain_text("absent")
                    expect(page.locator("#attendance-body")).to_contain_text("Inferred")

                    page.get_by_role("button", name="New session", exact=False).click()
                    page.locator("#session-date").fill("2099-06-04")
                    page.locator("#session-form").get_by_role("button", name="Create session").click()
                    expect(page.locator("#notice")).to_contain_text("Session created.")
                    row = page.locator("#sessions-body tr").filter(has_text="4 Jun 2099")
                    row.get_by_role("button", name="Cancel", exact=True).click()
                    expect(row).to_contain_text("cancelled")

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
                    page.get_by_role("button", name="Refresh", exact=False).click()
                    expect(page.locator("#login-screen")).to_be_visible()
                    expect(page.locator("#login-error")).to_contain_text("login expired")
                    assert not errors, errors
                    print(json.dumps({"browser": "Microsoft Edge", "checks": [
                        "login errors", "student account blocked from professor workspace",
                        "professor login", "dashboard data", "no tokens in browser storage",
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

