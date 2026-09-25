"""Static dashboard delivery and browser policy checks."""
from fastapi.testclient import TestClient
from app import create_app
from test_api import database, encoded_password

def test_dashboard_and_assets_are_served(database):
    with TestClient(create_app(database)) as client:
        home = client.get("/")
        assert home.status_code == 200
        assert "Your classroom starts here." in home.text
        assert "text/html" in home.headers["content-type"]
        assert "script-src 'self'" in home.headers["content-security-policy"]
        assert client.get("/assets/styles.css").status_code == 200
        assert client.get("/assets/app.js").status_code == 200
        assert client.get("/assets/../Attendance_Updated.db").status_code == 404

def test_api_docs_remain_accessible_and_data_requires_auth(database):
    with TestClient(create_app(database)) as client:
        docs = client.get("/docs")
        assert docs.status_code == 200
        assert "content-security-policy" not in docs.headers
        assert client.get("/api/students").status_code == 401

