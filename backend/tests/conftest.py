"""Pytest 公共夹具：每个测试使用独立隔离的 SQLite WAL 数据库文件。"""

from __future__ import annotations

import json
import os
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import NullPool

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ.setdefault("LABGUARD_JWT_SECRET_KEY", "test-secret-key-for-pytest-only-2026")

from backend.app.core.database import Base, get_db
from backend.app.core.security import UserRole, create_token, hash_password, mask_phone
from backend.app.main import create_app
from backend.app.models.entities import (
    Instrument,
    InstrumentStatus,
    RiskLevel,
    SafetyQualification,
    SafetyQuestion,
    User,
)


@pytest.fixture()
def test_db_engine(tmp_path):
    db_file = tmp_path / "test_labguard.db"
    url = f"sqlite:///{db_file.as_posix()}"
    engine = create_engine(
        url,
        connect_args={"check_same_thread": False, "timeout": 30},
        future=True,
        poolclass=NullPool,
    )

    @event.listens_for(engine, "connect")
    def _pragma(dbapi_conn, _rec):
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA journal_mode=WAL;")
        cur.execute("PRAGMA foreign_keys=ON;")
        cur.execute("PRAGMA busy_timeout=10000;")
        cur.close()

    Base.metadata.create_all(bind=engine)
    yield engine
    engine.dispose()


@pytest.fixture()
def db_session(test_db_engine):
    Session = sessionmaker(bind=test_db_engine, autoflush=False, autocommit=False, expire_on_commit=False)
    session = Session()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture()
def seeded(db_session):
    """预置基础角色、3 个风险等级仪器、题库和初始资质。"""
    now = datetime.now(UTC).replace(minute=0, second=0, microsecond=0)

    def _mk_user(no, uname, fname, role, credit=100, active=True):
        u = User(
            student_or_staff_no=no,
            username=uname,
            full_name=fname,
            password_hash=hash_password("Pass@1234", iterations=10_000),
            role=role,
            lab_group="测试课题组",
            phone_masked=mask_phone("13912345678"),
            credit_score=credit,
            is_active=active,
        )
        db_session.add(u)
        db_session.flush()
        return u

    student = _mk_user("S001", "stu1", "测试学生", UserRole.STUDENT.value, credit=100)
    student_low = _mk_user("S002", "stu_low", "低信用学生", UserRole.STUDENT.value, credit=50)
    student_no_qual = _mk_user("S003", "stu_nq", "无资质学生", UserRole.STUDENT.value, credit=100)
    mentor = _mk_user("T001", "mentor1", "测试导师", UserRole.MENTOR.value)
    lab_admin = _mk_user("A001", "admin1", "测试管理员", UserRole.LAB_ADMIN.value)
    sys_admin = _mk_user("SA01", "sys1", "系统管理员", UserRole.SYS_ADMIN.value)

    # 给 student 和 student_low 签发有效 L3 资质
    for u in (student, student_low):
        db_session.add(
            SafetyQualification(
                user_id=u.id,
                safety_level=3,
                cert_no=f"CERT-{u.username}-L3",
                issued_at=now - timedelta(days=1),
                expires_at=now + timedelta(days=180),
            )
        )

    # 给 student_no_qual 签发已过期的 L3 资质（测试过期拦截）
    db_session.add(
        SafetyQualification(
            user_id=student_no_qual.id,
            safety_level=3,
            cert_no="CERT-EXPIRED-L3",
            issued_at=now - timedelta(days=200),
            expires_at=now - timedelta(days=10),
        )
    )

    inst_l1 = Instrument(
        code="T-101",
        name="示波器",
        model="MSO54B",
        lab_room="201",
        category="电子测试",
        risk_level=RiskLevel.L1_NORMAL.value,
        status=InstrumentStatus.AVAILABLE.value,
        required_safety_level=1,
        max_duration_minutes=240,
        advance_days=14,
    )
    inst_l2 = Instrument(
        code="T-201",
        name="A100 节点",
        model="DGX-A100",
        lab_room="308",
        category="智能算力",
        risk_level=RiskLevel.L2_VALUABLE.value,
        status=InstrumentStatus.AVAILABLE.value,
        required_safety_level=2,
        max_duration_minutes=360,
        advance_days=14,
    )
    inst_l3 = Instrument(
        code="T-301",
        name="UR5e 机械臂",
        model="UR5e",
        lab_room="402",
        category="机器人控制",
        risk_level=RiskLevel.L3_HAZARDOUS.value,
        status=InstrumentStatus.AVAILABLE.value,
        required_safety_level=3,
        max_duration_minutes=180,
        advance_days=14,
    )
    db_session.add_all([inst_l1, inst_l2, inst_l3])

    for lvl in (1, 2, 3):
        for i in range(5):
            db_session.add(
                SafetyQuestion(
                    safety_level=lvl,
                    question_text=f"L{lvl} 安全测试题 {i + 1}",
                    options_json=json.dumps([{"key": "A", "text": "选项A"}, {"key": "B", "text": "选项B"}], ensure_ascii=False),
                    correct_option="A",
                    explanation=f"解析 {i + 1}",
                )
            )

    db_session.commit()
    return {
        "now": now,
        "student": student,
        "student_low": student_low,
        "student_no_qual": student_no_qual,
        "mentor": mentor,
        "lab_admin": lab_admin,
        "sys_admin": sys_admin,
        "inst_l1": inst_l1,
        "inst_l2": inst_l2,
        "inst_l3": inst_l3,
    }


@pytest.fixture()
def client(test_db_engine):
    Session = sessionmaker(bind=test_db_engine, autoflush=False, autocommit=False, expire_on_commit=False)
    app = create_app()

    def _override_get_db():
        db = Session()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _override_get_db
    with TestClient(app) as tc:
        yield tc


def auth_headers(user: User) -> dict[str, str]:
    token, _ = create_token(str(user.id), user.role, token_type="access")
    return {"Authorization": f"Bearer {token}"}
