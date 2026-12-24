"""CR-03 故障维护联动、防篡改哈希链审计与运营统计看板测试。"""

from __future__ import annotations

from datetime import timedelta

from backend.app.models.entities import AuditLog, Instrument
from backend.tests.conftest import auth_headers


def test_cr03_ticket_links_maintenance_and_warns_reservations(client, seeded, db_session):
    now = seeded["now"]
    stu_hdr = auth_headers(seeded["student"])
    adm_hdr = auth_headers(seeded["lab_admin"])
    inst_id = seeded["inst_l1"].id

    # 先创建一条预约
    r1 = client.post(
        "/api/v1/reservations",
        json={
            "instrument_id": inst_id,
            "start_time": (now + timedelta(hours=3)).isoformat(),
            "end_time": (now + timedelta(hours=5)).isoformat(),
            "purpose": "待预警预约",
        },
        headers=stu_hdr,
    )
    assert r1.status_code == 201
    rid = r1.json()["id"]

    # 提交带重叠维护窗口的故障工单
    t_resp = client.post(
        "/api/v1/tickets",
        json={
            "instrument_id": inst_id,
            "title": "电源模块过热检修",
            "description": "需更换散热风扇并校准输出",
            "severity": "HIGH",
            "window_start": (now + timedelta(hours=4)).isoformat(),
            "window_end": (now + timedelta(hours=7)).isoformat(),
        },
        headers=stu_hdr,
    )
    assert t_resp.status_code == 201
    ticket = t_resp.json()
    assert ticket["affected_reservation_count"] == 1

    # 仪器状态自动切为 MAINTENANCE（先刷新独立测试会话的一级缓存）
    db_session.expire_all()
    inst = db_session.get(Instrument, inst_id)
    assert inst.status == "MAINTENANCE"

    # 既有预约被标记受影响
    r1_after = client.get(f"/api/v1/reservations/{rid}", headers=stu_hdr).json()
    assert r1_after["affected_by_maintenance"] is True
    assert "故障维护" in r1_after["maintenance_notice"]

    # 维护窗口内的新预约必须返回 409
    blocked = client.post(
        "/api/v1/reservations",
        json={
            "instrument_id": inst_id,
            "start_time": (now + timedelta(hours=5)).isoformat(),
            "end_time": (now + timedelta(hours=6)).isoformat(),
            "purpose": "维护期冲突预约",
        },
        headers=stu_hdr,
    )
    assert blocked.status_code == 409
    assert blocked.json()["detail"]["code"] == "MAINTENANCE_WINDOW_CONFLICT"

    # 管理员解决工单后仪器自动恢复 AVAILABLE
    resolved = client.patch(
        f"/api/v1/tickets/{ticket['id']}",
        json={"status": "RESOLVED", "resolution_note": "已更换风扇并压测通过"},
        headers=adm_hdr,
    )
    assert resolved.status_code == 200
    db_session.refresh(inst)
    assert inst.status == "AVAILABLE"


def test_ticket_invalid_window(client, seeded):
    now = seeded["now"]
    hdr = auth_headers(seeded["student"])
    assert (
        client.post(
            "/api/v1/tickets",
            json={
                "instrument_id": seeded["inst_l1"].id,
                "title": "残缺窗口",
                "window_start": (now + timedelta(hours=1)).isoformat(),
            },
            headers=hdr,
        ).status_code
        == 400
    )


def test_audit_hash_chain_verify_and_tamper_detection(client, seeded, db_session):
    adm_hdr = auth_headers(seeded["lab_admin"])
    # 产生多条审计事件
    client.post("/api/v1/auth/login", json={"username": "stu1", "password": "Pass@1234"})
    client.get("/api/v1/instruments", headers=adm_hdr)

    verify_ok = client.get("/api/v1/audit/verify", headers=adm_hdr)
    assert verify_ok.status_code == 200
    assert verify_ok.json()["valid"] is True
    assert verify_ok.json()["verified_records"] >= 1

    # 学生无权查看或校验审计日志
    assert client.get("/api/v1/audit/logs", headers=auth_headers(seeded["student"])).status_code == 403
    assert client.get("/api/v1/audit/verify", headers=auth_headers(seeded["student"])).status_code == 403

    # 模拟数据库被恶意篡改
    log = db_session.query(AuditLog).order_by(AuditLog.id.asc()).first()
    log.after_summary = "TAMPERED_DATA"
    db_session.commit()

    verify_bad = client.get("/api/v1/audit/verify", headers=adm_hdr)
    assert verify_bad.status_code == 200
    assert verify_bad.json()["valid"] is False
    assert verify_bad.json()["broken_log_id"] == log.id


def test_stats_overview(client, seeded):
    hdr = auth_headers(seeded["student"])
    resp = client.get("/api/v1/stats/overview", headers=hdr)
    assert resp.status_code == 200
    data = resp.json()
    assert data["total_instruments"] == 3
    assert data["total_users"] >= 6
    assert "status_distribution" in data
    assert "instrument_usage" in data
