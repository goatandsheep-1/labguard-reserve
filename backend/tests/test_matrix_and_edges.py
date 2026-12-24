"""补充边界与矩阵测试：FSM 全跃迁矩阵、多工单并存、审计链删除检测与 RBAC 越权矩阵。"""

from __future__ import annotations

from datetime import timedelta

import pytest

from backend.app.models.entities import AuditLog, Instrument
from backend.app.services.fsm import resolve_transition
from backend.tests.conftest import auth_headers


@pytest.mark.parametrize(
    "current_status,action,expected_next",
    [
        ("PENDING_MENTOR", "mentor_approve", "PENDING_ADMIN"),
        ("PENDING_MENTOR", "mentor_reject", "REJECTED"),
        ("PENDING_ADMIN", "admin_approve", "APPROVED"),
        ("PENDING_ADMIN", "admin_reject", "REJECTED"),
        ("APPROVED", "checkin", "IN_USE"),
        ("IN_USE", "checkout", "COMPLETED"),
        ("PENDING_MENTOR", "cancel", "CANCELLED"),
        ("PENDING_ADMIN", "cancel", "CANCELLED"),
        ("APPROVED", "cancel", "CANCELLED"),
        ("APPROVED", "mark_no_show", "NO_SHOW"),
    ],
)
def test_fsm_all_valid_transitions(current_status, action, expected_next):
    rule = resolve_transition(current_status, action, "sys_admin", is_owner=False)
    assert rule.next_status.value == expected_next


@pytest.mark.parametrize(
    "current_status,action",
    [
        ("PENDING_MENTOR", "admin_approve"),
        ("PENDING_MENTOR", "checkin"),
        ("PENDING_ADMIN", "mentor_approve"),
        ("PENDING_ADMIN", "checkout"),
        ("APPROVED", "mentor_approve"),
        ("APPROVED", "checkout"),
        ("IN_USE", "cancel"),
        ("IN_USE", "mark_no_show"),
        ("COMPLETED", "checkin"),
        ("REJECTED", "admin_approve"),
        ("CANCELLED", "checkin"),
        ("NO_SHOW", "checkin"),
    ],
)
def test_fsm_invalid_transitions_rejected_409(current_status, action):
    with pytest.raises(Exception) as exc_info:
        resolve_transition(current_status, action, "sys_admin", is_owner=True)
    assert getattr(exc_info.value, "status_code", None) == 409


@pytest.mark.parametrize(
    "path,role_key,expected_status",
    [
        ("/api/v1/auth/users", "student", 403),
        ("/api/v1/auth/users", "mentor", 403),
        ("/api/v1/auth/users", "lab_admin", 200),
        ("/api/v1/auth/users", "sys_admin", 200),
        ("/api/v1/audit/logs", "student", 403),
        ("/api/v1/audit/logs", "mentor", 200),
        ("/api/v1/audit/logs", "lab_admin", 200),
        ("/api/v1/audit/verify", "student", 403),
        ("/api/v1/audit/verify", "sys_admin", 200),
    ],
)
def test_rbac_access_matrix(client, seeded, path, role_key, expected_status):
    resp = client.get(path, headers=auth_headers(seeded[role_key]))
    assert resp.status_code == expected_status


def test_multiple_open_tickets_keep_maintenance_until_all_resolved(client, seeded, db_session):
    adm_hdr = auth_headers(seeded["lab_admin"])
    inst_id = seeded["inst_l2"].id

    t1 = client.post(
        "/api/v1/tickets",
        json={"instrument_id": inst_id, "title": "显存散热故障", "severity": "HIGH"},
        headers=adm_hdr,
    ).json()
    t2 = client.post(
        "/api/v1/tickets",
        json={"instrument_id": inst_id, "title": "BMC 管理口离线", "severity": "CRITICAL"},
        headers=adm_hdr,
    ).json()

    # 进入 IN_PROGRESS
    in_prog = client.patch(
        f"/api/v1/tickets/{t1['id']}",
        json={"status": "IN_PROGRESS", "resolution_note": "更换导热硅脂"},
        headers=adm_hdr,
    )
    assert in_prog.status_code == 200
    assert in_prog.json()["status"] == "IN_PROGRESS"

    # 仅解决第一个工单，仪器必须仍处于 MAINTENANCE
    r1 = client.patch(
        f"/api/v1/tickets/{t1['id']}",
        json={"status": "RESOLVED", "resolution_note": "散热已恢复"},
        headers=adm_hdr,
    )
    assert r1.status_code == 200
    db_session.expire_all()
    assert db_session.get(Instrument, inst_id).status == "MAINTENANCE"

    # 关闭第二个工单后，仪器自动恢复 AVAILABLE
    r2 = client.patch(
        f"/api/v1/tickets/{t2['id']}",
        json={"status": "CLOSED", "resolution_note": "已重刷 BMC 固件"},
        headers=adm_hdr,
    )
    assert r2.status_code == 200
    db_session.expire_all()
    assert db_session.get(Instrument, inst_id).status == "AVAILABLE"

    # 列表接口包含全部 2 条工单
    listed = client.get("/api/v1/tickets", headers=adm_hdr)
    assert listed.status_code == 200
    assert len(listed.json()) == 2


def test_ticket_window_end_before_start_rejected(client, seeded):
    now = seeded["now"]
    resp = client.post(
        "/api/v1/tickets",
        json={
            "instrument_id": seeded["inst_l1"].id,
            "title": "非法时间窗工单",
            "window_start": (now + timedelta(hours=5)).isoformat(),
            "window_end": (now + timedelta(hours=2)).isoformat(),
        },
        headers=auth_headers(seeded["student"]),
    )
    assert resp.status_code == 400
    assert resp.json()["detail"]["code"] == "INVALID_WINDOW"


def test_audit_chain_detects_middle_row_deletion(client, seeded, db_session):
    adm_hdr = auth_headers(seeded["lab_admin"])
    for _ in range(3):
        client.post("/api/v1/auth/login", json={"username": "stu1", "password": "Pass@1234"})

    rows = db_session.query(AuditLog).order_by(AuditLog.id.asc()).all()
    assert len(rows) >= 3
    db_session.delete(rows[1])
    db_session.commit()

    verify = client.get("/api/v1/audit/verify", headers=adm_hdr)
    assert verify.status_code == 200
    assert verify.json()["valid"] is False
    assert "前驱" in verify.json()["reason"] or "断裂" in verify.json()["reason"]


def test_audit_logs_filter_and_admin_all_reservations(client, seeded):
    adm_hdr = auth_headers(seeded["lab_admin"])
    sys_hdr = auth_headers(seeded["sys_admin"])
    client.post("/api/v1/auth/login", json={"username": "stu1", "password": "Pass@1234"})
    logs = client.get("/api/v1/audit/logs?action=USER_LOGIN&limit=10", headers=adm_hdr)
    assert logs.status_code == 200
    assert all(x["action"] == "USER_LOGIN" for x in logs.json())

    # 覆盖 reservations scope=all 与 sys_admin pending
    assert client.get("/api/v1/reservations?scope=all", headers=adm_hdr).status_code == 200
    assert client.get("/api/v1/reservations?scope=pending", headers=sys_hdr).status_code == 200
    assert client.get("/api/v1/reservations?scope=all", headers=auth_headers(seeded["student"])).status_code == 200


def test_disabled_instrument_and_missing_reservation_404(client, seeded, db_session):
    inst = seeded["inst_l1"]
    inst.status = "DISABLED"
    db_session.commit()
    now = seeded["now"]
    resp = client.post(
        "/api/v1/reservations",
        json={
            "instrument_id": inst.id,
            "start_time": (now + timedelta(hours=2)).isoformat(),
            "end_time": (now + timedelta(hours=3)).isoformat(),
            "purpose": "停用仪器测试",
        },
        headers=auth_headers(seeded["student"]),
    )
    assert resp.status_code == 409
    assert resp.json()["detail"]["code"] == "INSTRUMENT_DISABLED"

    missing = client.get("/api/v1/reservations/99999", headers=auth_headers(seeded["lab_admin"]))
    assert missing.status_code == 404
    missing_inst = client.patch(
        "/api/v1/instruments/99999",
        json={"status": "AVAILABLE"},
        headers=auth_headers(seeded["lab_admin"]),
    )
    assert missing_inst.status_code == 404
