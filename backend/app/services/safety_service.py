"""安全准入在线测评、电子证书签发与有效资质校验服务。"""

from __future__ import annotations

import json
import secrets
from datetime import UTC, datetime, timedelta

from fastapi import HTTPException, status
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from backend.app.core.audit import record_audit
from backend.app.core.config import get_settings
from backend.app.models.entities import SafetyAttempt, SafetyQualification, SafetyQuestion, User


def ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def get_highest_valid_safety_level(db: Session, user_id: int, now: datetime | None = None) -> int:
    """查询用户当前未过期且未吊销的最高安全准入等级。"""
    ref = ensure_utc(now or datetime.now(UTC))
    quals = db.execute(
        select(SafetyQualification).where(
            SafetyQualification.user_id == user_id,
            SafetyQualification.is_revoked.is_(False),
        )
    ).scalars().all()
    levels = [q.safety_level for q in quals if ensure_utc(q.expires_at) > ref]
    return max(levels, default=0)


def get_exam_questions(db: Session, level: int) -> list[dict]:
    """拉取指定安全等级的考试题目（不返回正确答案）。"""
    if level not in (1, 2, 3):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"code": "INVALID_SAFETY_LEVEL", "message": "安全等级须为 1、2 或 3"},
        )
    rows = db.execute(
        select(SafetyQuestion).where(SafetyQuestion.safety_level == level).order_by(SafetyQuestion.id.asc())
    ).scalars().all()
    result = []
    for row in rows:
        result.append(
            {
                "id": row.id,
                "safety_level": row.safety_level,
                "question_text": row.question_text,
                "options": json.loads(row.options_json),
            }
        )
    return result


def submit_exam(
    db: Session,
    user: User,
    target_level: int,
    answers: list[dict],
    ip_address: str = "127.0.0.1",
) -> dict:
    """自动阅卷；达到及格线后签发 180 天有效期电子安全准入证书。"""
    settings = get_settings()
    questions = db.execute(
        select(SafetyQuestion).where(SafetyQuestion.safety_level == target_level).order_by(SafetyQuestion.id.asc())
    ).scalars().all()
    if not questions:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"code": "EXAM_EMPTY", "message": f"L{target_level} 安全题库暂未配置"},
        )

    ans_map = {int(a["question_id"]): str(a["selected_option"]).strip().upper() for a in answers}
    correct_count = 0
    wrong_explanations = []
    for q in questions:
        chosen = ans_map.get(q.id, "")
        if chosen == q.correct_option.strip().upper():
            correct_count += 1
        else:
            wrong_explanations.append(
                {
                    "question_id": q.id,
                    "correct_option": q.correct_option,
                    "explanation": q.explanation,
                }
            )

    total = len(questions)
    score = round(correct_count * 100 / total)
    passed = score >= settings.safety_pass_score

    attempt = SafetyAttempt(
        user_id=user.id,
        target_level=target_level,
        score=score,
        correct_count=correct_count,
        total_count=total,
        passed=passed,
    )
    db.add(attempt)

    qual = None
    if passed:
        now = datetime.now(UTC).replace(microsecond=0)
        expires = now + timedelta(days=settings.safety_valid_days)
        cert_no = f"LG-L{target_level}-{now.strftime('%Y%m%d')}-{secrets.token_hex(3).upper()}"
        qual = SafetyQualification(
            user_id=user.id,
            safety_level=target_level,
            cert_no=cert_no,
            issued_at=now,
            expires_at=expires,
            is_revoked=False,
        )
        db.add(qual)
        db.flush()
        record_audit(
            db,
            actor_id=user.id,
            actor_name=user.full_name,
            action="SAFETY_CERT_ISSUED",
            target_type="safety_qualification",
            target_id=qual.id,
            before_summary=f"level=L{target_level}",
            after_summary=f"score={score},cert_no={cert_no}",
            ip_address=ip_address,
        )
    else:
        record_audit(
            db,
            actor_id=user.id,
            actor_name=user.full_name,
            action="SAFETY_EXAM_FAILED",
            target_type="safety_attempt",
            target_id=user.id,
            before_summary=f"level=L{target_level}",
            after_summary=f"score={score},passed=False",
            ip_address=ip_address,
        )

    db.commit()
    if qual is not None:
        db.refresh(qual)

    return {
        "target_level": target_level,
        "score": score,
        "correct_count": correct_count,
        "total_count": total,
        "passed": passed,
        "pass_threshold": settings.safety_pass_score,
        "qualification": qual,
        "wrong_explanations": wrong_explanations,
    }


def list_user_qualifications(db: Session, user_id: int) -> list[dict]:
    now = datetime.now(UTC)
    rows = db.execute(
        select(SafetyQualification)
        .where(SafetyQualification.user_id == user_id)
        .order_by(desc(SafetyQualification.issued_at))
    ).scalars().all()
    out = []
    for q in rows:
        out.append(
            {
                "id": q.id,
                "user_id": q.user_id,
                "safety_level": q.safety_level,
                "cert_no": q.cert_no,
                "issued_at": ensure_utc(q.issued_at),
                "expires_at": ensure_utc(q.expires_at),
                "is_revoked": q.is_revoked,
                "is_valid": (not q.is_revoked) and ensure_utc(q.expires_at) > now,
            }
        )
    return out
