"""多级审批有限状态机（FSM）、CR-01 分级审批、CR-02 爽约与信用分门禁测试。"""

from __future__ import annotations

from datetime import timedelta

from backend.app.models.entities import Reservation, ReservationStatus
from backend.tests.conftest import auth_headers


def _slot(base, h_start, h_end):
    return (base + timedelta(hours=h_start)).isoformat(), (base + timedelta(hours=h_end)).isoformat()


def test_l1_auto_approve_checkin_checkout(client, seeded):
    s, e = _slot(seeded["now"], 2, 4)
    hdr = auth_headers(seeded["student"])
    created = client.post(
        "/api/v1/reservations",
        json={"instrument_id": seeded["inst_l1"].id, "start_time": s, "end_time": e, "purpose": "L1 自动审批实验"},
        headers=hdr,
    )
    assert created.status_code == 201
    body = created.json()
    assert body["status"] == "APPROVED"
    assert body["approval_logs"][0]["stage"] == "AUTO"

    rid = body["id"]
    ci = client.post(f"/api/v1/reservations/{rid}/action", json={"action": "checkin"}, headers=hdr)
    assert ci.status_code == 200
    assert ci.json()["status"] == "IN_USE"

    co = client.post(f"/api/v1/reservations/{rid}/action", json={"action": "checkout"}, headers=hdr)
    assert co.status_code == 200
    assert co.json()["status"] == "COMPLETED"

    # 已完成预约不可再次取消（非法状态跃迁 -> 409）
    bad = client.post(f"/api/v1/reservations/{rid}/action", json={"action": "cancel"}, headers=hdr)
    assert bad.status_code == 409


def test_l2_admin_single_approval(client, seeded):
    s, e = _slot(seeded["now"], 4, 6)
    stu_hdr = auth_headers(seeded["student"])
    created = client.post(
        "/api/v1/reservations",
        json={"instrument_id": seeded["inst_l2"].id, "start_time": s, "end_time": e, "purpose": "A100 训练任务"},
        headers=stu_hdr,
    )
    assert created.status_code == 201
    rid = created.json()["id"]
    assert created.json()["status"] == "PENDING_ADMIN"

    # 学生试图越权自审必须返回 403
    self_app = client.post(f"/api/v1/reservations/{rid}/action", json={"action": "admin_approve"}, headers=stu_hdr)
    assert self_app.status_code == 403

    # 导师无权执行管理员阶段审批
    mentor_try = client.post(
        f"/api/v1/reservations/{rid}/action",
        json={"action": "admin_approve"},
        headers=auth_headers(seeded["mentor"]),
    )
    assert mentor_try.status_code == 403

    # 管理员审批通过
    ok = client.post(
        f"/api/v1/reservations/{rid}/action",
        json={"action": "admin_approve", "comment": "同意算力配额"},
        headers=auth_headers(seeded["lab_admin"]),
    )
    assert ok.status_code == 200
    assert ok.json()["status"] == "APPROVED"


def test_cr01_l3_two_stage_approval_and_reject(client, seeded):
    s, e = _slot(seeded["now"], 5, 7)
    stu_hdr = auth_headers(seeded["student"])
    r = client.post(
        "/api/v1/reservations",
        json={"instrument_id": seeded["inst_l3"].id, "start_time": s, "end_time": e, "purpose": "UR5e 抓取验证"},
        headers=stu_hdr,
    )
    assert r.status_code == 201
    rid = r.json()["id"]
    assert r.json()["status"] == "PENDING_MENTOR"

    # 跳过导师直接管理员审批必须被 FSM 拦截返回 409
    skip = client.post(
        f"/api/v1/reservations/{rid}/action",
        json={"action": "admin_approve"},
        headers=auth_headers(seeded["lab_admin"]),
    )
    assert skip.status_code == 409

    # 导师审批队列可见
    pending_m = client.get("/api/v1/reservations?scope=pending", headers=auth_headers(seeded["mentor"]))
    assert any(item["id"] == rid for item in pending_m.json())

    # 导师批准 -> PENDING_ADMIN
    m_ok = client.post(
        f"/api/v1/reservations/{rid}/action",
        json={"action": "mentor_approve", "comment": "方案合规"},
        headers=auth_headers(seeded["mentor"]),
    )
    assert m_ok.status_code == 200
    assert m_ok.json()["status"] == "PENDING_ADMIN"

    # 管理员终审批准 -> APPROVED
    a_ok = client.post(
        f"/api/v1/reservations/{rid}/action",
        json={"action": "admin_approve", "comment": "防护达标"},
        headers=auth_headers(seeded["lab_admin"]),
    )
    assert a_ok.status_code == 200
    assert a_ok.json()["status"] == "APPROVED"
    assert len(a_ok.json()["approval_logs"]) == 2

    # 驳回分支测试
    s2, e2 = _slot(seeded["now"], 8, 9)
    r2 = client.post(
        "/api/v1/reservations",
        json={"instrument_id": seeded["inst_l3"].id, "start_time": s2, "end_time": e2, "purpose": "另一组测试"},
        headers=stu_hdr,
    )
    rid2 = r2.json()["id"]
    rej = client.post(
        f"/api/v1/reservations/{rid2}/action",
        json={"action": "mentor_reject", "comment": "缺乏急停预案"},
        headers=auth_headers(seeded["mentor"]),
    )
    assert rej.status_code == 200
    assert rej.json()["status"] == "REJECTED"
    assert rej.json()["reject_reason"] == "缺乏急停预案"


def test_cr02_low_credit_blocked_for_l3(client, seeded):
    s, e = _slot(seeded["now"], 10, 12)
    resp = client.post(
        "/api/v1/reservations",
        json={"instrument_id": seeded["inst_l3"].id, "start_time": s, "end_time": e, "purpose": "低信用测试"},
        headers=auth_headers(seeded["student_low"]),
    )
    assert resp.status_code == 403
    assert resp.json()["detail"]["code"] == "INSUFFICIENT_CREDIT_SCORE"


def test_cr02_no_show_sweep_releases_slot_and_deducts_credit(client, seeded, db_session):
    now = seeded["now"]
    stu = seeded["student"]
    # 直接插入一条已逾期 30 分钟未签到的 APPROVED 预约
    overdue_res = Reservation(
        user_id=stu.id,
        instrument_id=seeded["inst_l1"].id,
        start_time=now - timedelta(minutes=30),
        end_time=now + timedelta(minutes=60),
        purpose="逾期未签到预约",
        status=ReservationStatus.APPROVED.value,
    )
    db_session.add(overdue_res)
    db_session.commit()
    db_session.refresh(overdue_res)

    sweep = client.post("/api/v1/reservations/sweep-no-show", headers=auth_headers(seeded["lab_admin"]))
    assert sweep.status_code == 200
    assert sweep.json()["released_count"] == 1
    assert overdue_res.id in sweep.json()["released_reservation_ids"]

    db_session.refresh(overdue_res)
    db_session.refresh(stu)
    assert overdue_res.status == ReservationStatus.NO_SHOW.value
    assert stu.credit_score == 90


def test_overlapping_and_adjacent_slot_rules(client, seeded):
    now = seeded["now"]
    hdr = auth_headers(seeded["student"])
    inst_id = seeded["inst_l1"].id
    r1 = client.post(
        "/api/v1/reservations",
        json={"instrument_id": inst_id, "start_time": (now + timedelta(hours=2)).isoformat(), "end_time": (now + timedelta(hours=4)).isoformat(), "purpose": "第一时段"},
        headers=hdr,
    )
    assert r1.status_code == 201

    # 部分重叠必须返回 409
    r_overlap = client.post(
        "/api/v1/reservations",
        json={"instrument_id": inst_id, "start_time": (now + timedelta(hours=3)).isoformat(), "end_time": (now + timedelta(hours=5)).isoformat(), "purpose": "重叠时段"},
        headers=hdr,
    )
    assert r_overlap.status_code == 409

    # 首尾相接（半开区间 [2,4) 与 [4,6)）必须允许
    r_adj = client.post(
        "/api/v1/reservations",
        json={"instrument_id": inst_id, "start_time": (now + timedelta(hours=4)).isoformat(), "end_time": (now + timedelta(hours=6)).isoformat(), "purpose": "紧邻时段"},
        headers=hdr,
    )
    assert r_adj.status_code == 201


def test_time_boundary_validations(client, seeded):
    now = seeded["now"]
    hdr = auth_headers(seeded["student"])
    inst_id = seeded["inst_l1"].id

    # 过去时间
    assert (
        client.post(
            "/api/v1/reservations",
            json={"instrument_id": inst_id, "start_time": (now - timedelta(hours=2)).isoformat(), "end_time": (now - timedelta(hours=1)).isoformat(), "purpose": "过去时间"},
            headers=hdr,
        ).status_code
        == 400
    )
    # 超过单次最大时长（L1 最大 240 分钟）
    assert (
        client.post(
            "/api/v1/reservations",
            json={"instrument_id": inst_id, "start_time": (now + timedelta(hours=2)).isoformat(), "end_time": (now + timedelta(hours=10)).isoformat(), "purpose": "超长预约"},
            headers=hdr,
        ).status_code
        == 400
    )
    # 超过最大提前天数（14 天）
    assert (
        client.post(
            "/api/v1/reservations",
            json={"instrument_id": inst_id, "start_time": (now + timedelta(days=30)).isoformat(), "end_time": (now + timedelta(days=30, hours=2)).isoformat(), "purpose": "超前预约"},
            headers=hdr,
        ).status_code
        == 400
    )
    # 结束早于开始 -> Pydantic 422
    assert (
        client.post(
            "/api/v1/reservations",
            json={"instrument_id": inst_id, "start_time": (now + timedelta(hours=5)).isoformat(), "end_time": (now + timedelta(hours=3)).isoformat(), "purpose": "倒置时间"},
            headers=hdr,
        ).status_code
        == 422
    )


def test_cancel_and_student_privacy(client, seeded):
    s, e = _slot(seeded["now"], 12, 13)
    stu_hdr = auth_headers(seeded["student"])
    created = client.post(
        "/api/v1/reservations",
        json={"instrument_id": seeded["inst_l1"].id, "start_time": s, "end_time": e, "purpose": "待取消测试"},
        headers=stu_hdr,
    )
    rid = created.json()["id"]

    # 其他学生无权查看或取消
    other = auth_headers(seeded["student_low"])
    assert client.get(f"/api/v1/reservations/{rid}", headers=other).status_code == 403
    assert client.post(f"/api/v1/reservations/{rid}/action", json={"action": "cancel"}, headers=other).status_code == 403
    assert client.get("/api/v1/reservations?scope=pending", headers=other).status_code == 403

    # 本人取消成功
    ok = client.post(f"/api/v1/reservations/{rid}/action", json={"action": "cancel"}, headers=stu_hdr)
    assert ok.status_code == 200
    assert ok.json()["status"] == "CANCELLED"
