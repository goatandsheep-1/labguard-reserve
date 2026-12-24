"""安全准入测评与电子资质证书 API 路由。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from backend.app.core.database import get_db
from backend.app.core.security import get_current_user
from backend.app.models.entities import SafetyAttempt, User
from backend.app.schemas.dto import (
    SafetyQualificationOut,
    SafetyQuestionOut,
    SafetySubmitRequest,
    SafetySubmitResult,
)
from backend.app.services.safety_service import (
    ensure_utc,
    get_exam_questions,
    get_highest_valid_safety_level,
    list_user_qualifications,
    submit_exam,
)

router = APIRouter(prefix="/safety", tags=["安全准入测评"])


@router.get("/exam/{level}", response_model=list[SafetyQuestionOut])
def fetch_exam(
    level: int,
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
):
    return get_exam_questions(db, level)


@router.post("/submit", response_model=SafetySubmitResult)
def submit_safety_exam(
    payload: SafetySubmitRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    res = submit_exam(
        db,
        current_user,
        payload.target_level,
        [a.model_dump() for a in payload.answers],
        ip_address=request.client.host if request.client else "127.0.0.1",
    )
    qual_out = None
    if res["qualification"] is not None:
        q = res["qualification"]
        qual_out = SafetyQualificationOut(
            id=q.id,
            user_id=q.user_id,
            safety_level=q.safety_level,
            cert_no=q.cert_no,
            issued_at=ensure_utc(q.issued_at),
            expires_at=ensure_utc(q.expires_at),
            is_revoked=q.is_revoked,
            is_valid=True,
        )
    return SafetySubmitResult(
        target_level=res["target_level"],
        score=res["score"],
        correct_count=res["correct_count"],
        total_count=res["total_count"],
        passed=res["passed"],
        pass_threshold=res["pass_threshold"],
        qualification=qual_out,
        wrong_explanations=res["wrong_explanations"],
    )


@router.get("/qualifications/me")
def my_qualifications(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    quals = list_user_qualifications(db, current_user.id)
    highest = get_highest_valid_safety_level(db, current_user.id)
    attempts = db.execute(
        select(SafetyAttempt)
        .where(SafetyAttempt.user_id == current_user.id)
        .order_by(desc(SafetyAttempt.submitted_at))
        .limit(10)
    ).scalars().all()
    return {
        "highest_valid_level": highest,
        "qualifications": quals,
        "recent_attempts": [
            {
                "id": a.id,
                "target_level": a.target_level,
                "score": a.score,
                "correct_count": a.correct_count,
                "total_count": a.total_count,
                "passed": a.passed,
                "submitted_at": ensure_utc(a.submitted_at),
            }
            for a in attempts
        ],
    }
