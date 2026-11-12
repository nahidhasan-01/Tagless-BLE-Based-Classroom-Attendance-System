"""A fresh clone can initialize a complete fictional database without risking live files."""
from contextlib import closing
import sqlite3
import pytest
from fastapi.testclient import TestClient
from app import create_app
from init_demo import initialize
from auth import set_account_password

def test_demo_database_is_complete_fictional_and_has_no_credentials(tmp_path):
    path=initialize(tmp_path/'demo.db')
    with closing(sqlite3.connect(path)) as c:
        assert c.execute('PRAGMA integrity_check').fetchone()[0]=='ok'
        assert not c.execute('PRAGMA foreign_key_check').fetchall()
        assert c.execute("SELECT COUNT(*) FROM users WHERE role='STUDENT'").fetchone()[0]==45
        assert c.execute("SELECT COUNT(*) FROM users WHERE role='PROFESSOR'").fetchone()[0]==5
        assert c.execute("SELECT COUNT(*) FROM users WHERE role='ADMIN'").fetchone()[0]==0
        assert c.execute('SELECT COUNT(*) FROM enrollments').fetchone()[0]==360
        assert c.execute('SELECT COUNT(*) FROM courses').fetchone()[0]==8
        assert c.execute('SELECT COUNT(*) FROM classrooms').fetchone()[0]==7
        assert c.execute('SELECT COUNT(*) FROM users WHERE password_hash IS NOT NULL').fetchone()[0]==0
        assert c.execute('SELECT COUNT(*) FROM auth_sessions').fetchone()[0]==0
    set_account_password(path,'S1003','Test-only-password-for-demo')
    with TestClient(create_app(path)) as client:
        response=client.post('/api/auth/login',data={'username':'S1003','password':'Test-only-password-for-demo'})
        client.headers['Authorization']='Bearer '+response.json()['access_token']
        assert client.get('/api/health').status_code==200
        assert len(client.get('/api/me/courses').json()['data'])==8
        assert client.get('/api/admin/users').status_code==403

def test_demo_refuses_to_overwrite_any_existing_file(tmp_path):
    path=tmp_path/'existing.db'
    path.write_bytes(b'preserve this file')
    with pytest.raises(FileExistsError):initialize(path)
    assert path.read_bytes()==b'preserve this file'
