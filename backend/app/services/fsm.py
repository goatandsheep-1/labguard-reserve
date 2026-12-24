"""声明式仪器预约多级审批有限状态机（FSM）。"""

from __future__ import annotations

from dataclasses import dataclass

from fastapi import HTTPException, status

from backend.app.core.security import UserRole
from backend.app.models.entities import ReservationStatus


@dataclass(frozen=True)
class TransitionRule:
    next_status: ReservationStatus
    allowed_roles: frozenset[str]
    owner_allowed: bool = False
    approval_stage: str | None = None
    approval_decision: str | None = None


ADMIN_ROLES = frozenset({UserRole.LAB_ADMIN.value, UserRole.SYS_ADMIN.value})
MENTOR_ROLES = frozenset({UserRole.MENTOR.value, UserRole.SYS_ADMIN.value})
ALL_ROLES = frozenset(
    {UserRole.STUDENT.value, UserRole.MENTOR.value, UserRole.LAB_ADMIN.value, UserRole.SYS_ADMIN.value}
)

# 声明式状态转换表：(当前状态, 动作) -> 转换规则
TRANSITION_TABLE: dict[tuple[str, str], TransitionRule] = {
    (ReservationStatus.PENDING_MENTOR.value, "mentor_approve"): TransitionRule(
        next_status=ReservationStatus.PENDING_ADMIN,
        allowed_roles=MENTOR_ROLES,
        approval_stage="MENTOR",
        approval_decision="APPROVED",
    ),
    (ReservationStatus.PENDING_MENTOR.value, "mentor_reject"): TransitionRule(
        next_status=ReservationStatus.REJECTED,
        allowed_roles=MENTOR_ROLES,
        approval_stage="MENTOR",
        approval_decision="REJECTED",
    ),
    (ReservationStatus.PENDING_ADMIN.value, "admin_approve"): TransitionRule(
        next_status=ReservationStatus.APPROVED,
        allowed_roles=ADMIN_ROLES,
        approval_stage="ADMIN",
        approval_decision="APPROVED",
    ),
    (ReservationStatus.PENDING_ADMIN.value, "admin_reject"): TransitionRule(
        next_status=ReservationStatus.REJECTED,
        allowed_roles=ADMIN_ROLES,
        approval_stage="ADMIN",
        approval_decision="REJECTED",
    ),
    (ReservationStatus.APPROVED.value, "checkin"): TransitionRule(
        next_status=ReservationStatus.IN_USE,
        allowed_roles=ADMIN_ROLES,
        owner_allowed=True,
    ),
    (ReservationStatus.IN_USE.value, "checkout"): TransitionRule(
        next_status=ReservationStatus.COMPLETED,
        allowed_roles=ADMIN_ROLES,
        owner_allowed=True,
    ),
    (ReservationStatus.PENDING_MENTOR.value, "cancel"): TransitionRule(
        next_status=ReservationStatus.CANCELLED,
        allowed_roles=ADMIN_ROLES,
        owner_allowed=True,
    ),
    (ReservationStatus.PENDING_ADMIN.value, "cancel"): TransitionRule(
        next_status=ReservationStatus.CANCELLED,
        allowed_roles=ADMIN_ROLES,
        owner_allowed=True,
    ),
    (ReservationStatus.APPROVED.value, "cancel"): TransitionRule(
        next_status=ReservationStatus.CANCELLED,
        allowed_roles=ADMIN_ROLES,
        owner_allowed=True,
    ),
    (ReservationStatus.APPROVED.value, "mark_no_show"): TransitionRule(
        next_status=ReservationStatus.NO_SHOW,
        allowed_roles=ADMIN_ROLES,
    ),
}


def resolve_transition(
    current_status: str,
    action: str,
    actor_role: str,
    *,
    is_owner: bool,
) -> TransitionRule:
    """校验并返回合法状态转换规则；非法跃迁返回 409，越权操作返回 403。"""
    rule = TRANSITION_TABLE.get((current_status, action))
    if rule is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "code": "INVALID_STATE_TRANSITION",
                "message": f"当前预约状态 {current_status} 不允许执行动作 {action}",
            },
        )
    has_role = actor_role in rule.allowed_roles
    if not has_role and not (rule.owner_allowed and is_owner):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={
                "code": "TRANSITION_FORBIDDEN",
                "message": f"角色 {actor_role} 无权对他人预约执行动作 {action}",
            },
        )
    return rule
