"""防篡改操作审计日志查询与哈希链完整性校验 API 路由。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from backend.app.core.audit import verify_audit_chain
from backend.app.core.database import get_db
from backend.app.core.security import UserRole, require_roles
from backend.app.models.entities import AuditLog, User
from backend.app.schemas.dto import AuditLogOut

router = APIRouter(prefix="/audit", tags=["安全审计"])


@router.get("/logs", response_model=list[AuditLogOut])
def list_audit_logs(
    action: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    _admin: User = Depends(require_roles(UserRole.LAB_ADMIN, UserRole.SYS_ADMIN, UserRole.MENTOR)),
    db: Session = Depends(get_db),
):
    stmt = select(AuditLog).order_by(desc(AuditLog.id)).limit(limit)
    if action:
        stmt = stmt.where(AuditLog.action == action)
    return db.execute(stmt).scalars().all()


@router.get("/verify")
def verify_chain(
    _admin: User = Depends(require_roles(UserRole.LAB_ADMIN, UserRole.SYS_ADMIN, UserRole.MENTOR)),
    db: Session = Depends(get_db),
):
    return verify_audit_chain(db)
