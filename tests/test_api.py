import pytest
import json
from app import create_app, db


@pytest.fixture(scope="module")
def app():
    app = create_app("testing")
    with app.app_context():
        db.create_all()
        yield app
        db.drop_all()


@pytest.fixture(scope="module")
def client(app):
    return app.test_client()


@pytest.fixture(scope="module")
def auth_headers(client):
    # Register
    client.post("/api/v1/auth/register", json={
        "first_name": "Test", "last_name": "User",
        "email": "test@office.com", "password": "Test@1234",
        "employee_code": "TST-001", "role": "super_admin"
    })
    # Login
    resp = client.post("/api/v1/auth/login", json={
        "email": "test@office.com", "password": "Test@1234"
    })
    token = resp.get_json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


# ── Auth Tests ─────────────────────────────────────────────────────────────────

def test_health(client):
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.get_json()["status"] == "ok"


def test_register(client):
    resp = client.post("/api/v1/auth/register", json={
        "first_name": "Jane", "last_name": "Doe",
        "email": "jane@office.com", "password": "Jane@1234",
        "employee_code": "EMP-002"
    })
    assert resp.status_code == 201
    data = resp.get_json()
    assert "access_token" in data
    assert data["employee"]["email"] == "jane@office.com"


def test_register_duplicate_email(client):
    client.post("/api/v1/auth/register", json={
        "first_name": "Dup", "last_name": "User",
        "email": "dup@office.com", "password": "Dup@1234",
        "employee_code": "EMP-DUP"
    })
    resp = client.post("/api/v1/auth/register", json={
        "first_name": "Dup2", "last_name": "User2",
        "email": "dup@office.com", "password": "Dup@1234",
        "employee_code": "EMP-DUP2"
    })
    assert resp.status_code == 409


def test_login_success(client):
    resp = client.post("/api/v1/auth/login", json={
        "email": "test@office.com", "password": "Test@1234"
    })
    assert resp.status_code == 200
    assert "access_token" in resp.get_json()


def test_login_wrong_password(client):
    resp = client.post("/api/v1/auth/login", json={
        "email": "test@office.com", "password": "wrongpass"
    })
    assert resp.status_code == 401


def test_me(client, auth_headers):
    resp = client.get("/api/v1/auth/me", headers=auth_headers)
    assert resp.status_code == 200
    assert resp.get_json()["email"] == "test@office.com"


def test_logout(client, auth_headers):
    resp = client.post("/api/v1/auth/logout", headers=auth_headers)
    assert resp.status_code == 200


# ── Department Tests ───────────────────────────────────────────────────────────

def test_create_department(client, auth_headers):
    resp = client.post("/api/v1/departments/", json={
        "name": "Engineering", "description": "Dev team"
    }, headers=auth_headers)
    assert resp.status_code == 201
    assert resp.get_json()["department"]["name"] == "Engineering"


def test_list_departments(client, auth_headers):
    resp = client.get("/api/v1/departments/", headers=auth_headers)
    assert resp.status_code == 200
    assert "departments" in resp.get_json()


# ── Attendance Tests ───────────────────────────────────────────────────────────

def test_check_in(client, auth_headers):
    resp = client.post("/api/v1/attendance/check-in", headers=auth_headers)
    assert resp.status_code in (201, 200, 400)  # 400 if already checked in today


def test_check_out(client, auth_headers):
    resp = client.post("/api/v1/attendance/check-out", headers=auth_headers)
    assert resp.status_code in (200, 400)


def test_my_attendance(client, auth_headers):
    resp = client.get("/api/v1/attendance/my", headers=auth_headers)
    assert resp.status_code == 200
    assert "records" in resp.get_json()


# ── Leave Tests ────────────────────────────────────────────────────────────────

def test_apply_leave(client, auth_headers):
    from datetime import date, timedelta
    start = (date.today() + timedelta(days=7)).isoformat()
    end   = (date.today() + timedelta(days=9)).isoformat()
    resp = client.post("/api/v1/leaves/apply", json={
        "leave_type": "casual",
        "start_date": start,
        "end_date":   end,
        "reason":     "Personal work"
    }, headers=auth_headers)
    assert resp.status_code == 201
    data = resp.get_json()
    assert data["leave"]["total_days"] == 3


def test_my_leaves(client, auth_headers):
    resp = client.get("/api/v1/leaves/my", headers=auth_headers)
    assert resp.status_code == 200
    assert "leaves" in resp.get_json()


# ── Payroll Tests ──────────────────────────────────────────────────────────────

def test_my_payslips(client, auth_headers):
    resp = client.get("/api/v1/payroll/my", headers=auth_headers)
    assert resp.status_code == 200
