"""仪器目录、多维检索、CRUD 权限与时间片查询测试。"""

from __future__ import annotations

from datetime import timedelta

from backend.tests.conftest import auth_headers


def test_list_and_filter_instruments(client, seeded):
    hdr = auth_headers(seeded["student"])
    all_rows = client.get("/api/v1/instruments", headers=hdr)
    assert all_rows.status_code == 200
    assert len(all_rows.json()) == 3

    filtered = client.get("/api/v1/instruments?risk_level=L3_HAZARDOUS", headers=hdr)
    assert filtered.status_code == 200
    assert len(filtered.json()) == 1
    assert filtered.json()[0]["code"] == "T-301"

    kw = client.get("/api/v1/instruments?keyword=示波器", headers=hdr)
    assert kw.status_code == 200
    assert len(kw.json()) == 1

    room = client.get("/api/v1/instruments?lab_room=308", headers=hdr)
    assert len(room.json()) == 1


def test_get_instrument_not_found(client, seeded):
    resp = client.get("/api/v1/instruments/99999", headers=auth_headers(seeded["student"]))
    assert resp.status_code == 404


def test_create_update_instrument_rbac(client, seeded):
    payload = {
        "code": "T-901",
        "name": "便携式频谱分析仪",
        "model": "RSA306B",
        "lab_room": "208",
        "category": "电子测试",
        "risk_level": "L1_NORMAL",
        "required_safety_level": 1,
        "max_duration_minutes": 180,
        "advance_days": 7,
        "description": "测试仪器",
    }
    # 学生无权新增
    assert client.post("/api/v1/instruments", json=payload, headers=auth_headers(seeded["student"])).status_code == 403

    # 管理员新增成功
    adm = auth_headers(seeded["lab_admin"])
    created = client.post("/api/v1/instruments", json=payload, headers=adm)
    assert created.status_code == 201
    inst_id = created.json()["id"]

    # 编号重复返回 409
    assert client.post("/api/v1/instruments", json=payload, headers=adm).status_code == 409

    # 更新状态并校验乐观锁版本号递增
    updated = client.patch(f"/api/v1/instruments/{inst_id}", json={"status": "DISABLED"}, headers=adm)
    assert updated.status_code == 200
    assert updated.json()["status"] == "DISABLED"
    assert updated.json()["version"] == 2


def test_instrument_slots_includes_reservations_and_maintenance(client, seeded):
    now = seeded["now"]
    stu_hdr = auth_headers(seeded["student"])
    inst_id = seeded["inst_l1"].id
    start = (now + timedelta(hours=3)).isoformat()
    end = (now + timedelta(hours=5)).isoformat()
    r = client.post(
        "/api/v1/reservations",
        json={"instrument_id": inst_id, "start_time": start, "end_time": end, "purpose": "波形测试实验"},
        headers=stu_hdr,
    )
    assert r.status_code == 201

    t_start = (now + timedelta(hours=6)).isoformat()
    t_end = (now + timedelta(hours=8)).isoformat()
    t = client.post(
        "/api/v1/tickets",
        json={
            "instrument_id": inst_id,
            "title": "探头校准",
            "severity": "MEDIUM",
            "window_start": t_start,
            "window_end": t_end,
        },
        headers=auth_headers(seeded["lab_admin"]),
    )
    assert t.status_code == 201

    slots = client.get(f"/api/v1/instruments/{inst_id}/slots?days=7", headers=stu_hdr)
    assert slots.status_code == 200
    types = {s["slot_type"] for s in slots.json()}
    assert types == {"RESERVATION", "MAINTENANCE"}
