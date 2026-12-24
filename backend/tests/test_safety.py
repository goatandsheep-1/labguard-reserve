"""安全准入在线测评、证书签发、过期拦截与资质门禁测试。"""

from __future__ import annotations

from datetime import timedelta

from backend.tests.conftest import auth_headers


def test_fetch_exam_hides_correct_option(client, seeded):
    resp = client.get("/api/v1/safety/exam/1", headers=auth_headers(seeded["student"]))
    assert resp.status_code == 200
    qs = resp.json()
    assert len(qs) == 5
    for q in qs:
        assert "correct_option" not in q


def test_fetch_exam_invalid_level(client, seeded):
    resp = client.get("/api/v1/safety/exam/9", headers=auth_headers(seeded["student"]))
    assert resp.status_code == 400


def test_submit_exam_pass_and_issue_cert(client, seeded):
    hdr = auth_headers(seeded["student_no_qual"])
    qs = client.get("/api/v1/safety/exam/2", headers=hdr).json()
    answers = [{"question_id": q["id"], "selected_option": "A"} for q in qs]
    res = client.post("/api/v1/safety/submit", json={"target_level": 2, "answers": answers}, headers=hdr)
    assert res.status_code == 200
    data = res.json()
    assert data["passed"] is True
    assert data["score"] == 100
    assert data["qualification"]["cert_no"].startswith("LG-L2-")

    quals = client.get("/api/v1/safety/qualifications/me", headers=hdr).json()
    assert quals["highest_valid_level"] == 2
    assert len(quals["recent_attempts"]) == 1


def test_submit_exam_fail_no_cert(client, seeded):
    hdr = auth_headers(seeded["student_no_qual"])
    qs = client.get("/api/v1/safety/exam/3", headers=hdr).json()
    # 全选错误项 B
    answers = [{"question_id": q["id"], "selected_option": "B"} for q in qs]
    res = client.post("/api/v1/safety/submit", json={"target_level": 3, "answers": answers}, headers=hdr)
    assert res.status_code == 200
    data = res.json()
    assert data["passed"] is False
    assert data["score"] == 0
    assert data["qualification"] is None
    assert len(data["wrong_explanations"]) == 5


def test_expired_qualification_blocks_reservation(client, seeded):
    now = seeded["now"]
    hdr = auth_headers(seeded["student_no_qual"])
    resp = client.post(
        "/api/v1/reservations",
        json={
            "instrument_id": seeded["inst_l3"].id,
            "start_time": (now + timedelta(hours=3)).isoformat(),
            "end_time": (now + timedelta(hours=4)).isoformat(),
            "purpose": "试图使用过期资质预约",
        },
        headers=hdr,
    )
    assert resp.status_code == 403
    assert resp.json()["detail"]["code"] == "SAFETY_QUALIFICATION_REQUIRED"
    assert resp.json()["detail"]["current_level"] == 0


def test_expired_qualification_blocks_checkin(client, seeded, db_session):
    """预约创建时资质有效，但签到前资质被吊销或过期时，双节点校验必须拦截。"""
    from backend.app.models.entities import SafetyQualification

    now = seeded["now"]
    stu = seeded["student"]
    hdr = auth_headers(stu)
    created = client.post(
        "/api/v1/reservations",
        json={
            "instrument_id": seeded["inst_l1"].id,
            "start_time": (now + timedelta(hours=1)).isoformat(),
            "end_time": (now + timedelta(hours=2)).isoformat(),
            "purpose": "双节点资质校验实验",
        },
        headers=hdr,
    )
    assert created.status_code == 201
    res_id = created.json()["id"]

    # 吊销该学生所有资质
    db_session.query(SafetyQualification).filter(SafetyQualification.user_id == stu.id).update({"is_revoked": True})
    db_session.commit()

    checkin = client.post(f"/api/v1/reservations/{res_id}/action", json={"action": "checkin"}, headers=hdr)
    assert checkin.status_code == 403
    assert checkin.json()["detail"]["code"] == "SAFETY_QUALIFICATION_EXPIRED"
