"""认证、令牌刷新、密码安全与 RBAC 越权拦截测试。"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import jwt

from backend.app.core.config import get_settings
from backend.app.core.security import create_token, hash_password, mask_phone, verify_password
from backend.tests.conftest import auth_headers


def test_health_check(client):
    resp = client.get("/api/v1/health")
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"
    assert "X-Process-Time-Ms" in resp.headers


def test_password_hash_and_verify():
    h = hash_password("Strong#Pass2026", iterations=5_000)
    assert verify_password("Strong#Pass2026", h) is True
    assert verify_password("wrong-password", h) is False
    assert verify_password("Strong#Pass2026", "malformed-hash") is False


def test_mask_phone():
    assert mask_phone("13812345678") == "138****5678"
    assert mask_phone("") == ""
    assert mask_phone("1234") == "****"


def test_register_and_duplicate_conflict(client, seeded):
    payload = {
        "student_or_staff_no": "20249999001",
        "username": "new_stu",
        "full_name": "新同学",
        "password": "Password123",
        "lab_group": "AI实验室",
        "phone": "13988887777",
    }
    r1 = client.post("/api/v1/auth/register", json=payload)
    assert r1.status_code == 201
    data = r1.json()
    assert data["role"] == "student"
    assert data["phone_masked"] == "139****7777"
    assert "password_hash" not in data

    r2 = client.post("/api/v1/auth/register", json=payload)
    assert r2.status_code == 409


def test_login_success_and_invalid_password(client, seeded):
    ok = client.post("/api/v1/auth/login", json={"username": "stu1", "password": "Pass@1234"})
    assert ok.status_code == 200
    body = ok.json()
    assert body["token_type"] == "bearer"
    assert body["access_token"]
    assert body["refresh_token"]

    bad = client.post("/api/v1/auth/login", json={"username": "stu1", "password": "wrong"})
    assert bad.status_code == 401
    assert bad.json()["detail"]["code"] == "INVALID_CREDENTIALS"


def test_refresh_token_and_type_mismatch(client, seeded):
    login = client.post("/api/v1/auth/login", json={"username": "stu1", "password": "Pass@1234"}).json()
    refreshed = client.post("/api/v1/auth/refresh", json={"refresh_token": login["refresh_token"]})
    assert refreshed.status_code == 200
    assert refreshed.json()["access_token"]

    # 使用 access_token 冒充 refresh_token 必须被拒绝
    bad = client.post("/api/v1/auth/refresh", json={"refresh_token": login["access_token"]})
    assert bad.status_code == 401
    assert bad.json()["detail"]["code"] == "TOKEN_TYPE_MISMATCH"


def test_expired_and_invalid_token_rejected(client, seeded):
    assert client.get("/api/v1/auth/me").status_code == 401
    assert client.get("/api/v1/auth/me", headers={"Authorization": "Bearer not-a-jwt"}).status_code == 401

    settings = get_settings()
    expired = jwt.encode(
        {
            "sub": str(seeded["student"].id),
            "role": "student",
            "typ": "access",
            "exp": int((datetime.now(UTC) - timedelta(minutes=5)).timestamp()),
        },
        settings.jwt_secret_key,
        algorithm=settings.jwt_algorithm,
    )
    resp = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {expired}"})
    assert resp.status_code == 401
    assert resp.json()["detail"]["code"] == "TOKEN_EXPIRED"


def test_get_me_and_rbac_user_management(client, seeded):
    me = client.get("/api/v1/auth/me", headers=auth_headers(seeded["student"]))
    assert me.status_code == 200
    assert me.json()["highest_safety_level"] == 3

    # 学生无权查看全员用户列表
    denied = client.get("/api/v1/auth/users", headers=auth_headers(seeded["student"]))
    assert denied.status_code == 403

    # 管理员可查看用户列表，但只有 sys_admin 可改角色
    users = client.get("/api/v1/auth/users", headers=auth_headers(seeded["lab_admin"]))
    assert users.status_code == 200
    assert len(users.json()) >= 6

    deny_patch = client.patch(
        f"/api/v1/auth/users/{seeded['student'].id}",
        json={"role": "mentor"},
        headers=auth_headers(seeded["lab_admin"]),
    )
    assert deny_patch.status_code == 403

    ok_patch = client.patch(
        f"/api/v1/auth/users/{seeded['student'].id}",
        json={"role": "mentor", "credit_score": 88},
        headers=auth_headers(seeded["sys_admin"]),
    )
    assert ok_patch.status_code == 200
    assert ok_patch.json()["role"] == "mentor"
    assert ok_patch.json()["credit_score"] == 88


def test_disabled_user_blocked(client, seeded, db_session):
    stu = seeded["student"]
    token, _ = create_token(str(stu.id), stu.role, token_type="access")
    stu.is_active = False
    db_session.commit()

    resp = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 401
    login = client.post("/api/v1/auth/login", json={"username": "stu1", "password": "Pass@1234"})
    assert login.status_code == 403
