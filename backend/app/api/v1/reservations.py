"""仪器预约、多级审批 FSM 动作驱动与爽约释放 API 路由。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import desc, select
from sqlalchemy.orm import Session, selectinload

from backend.app.core.database import get_db
from backend.app.core.security import UserRole, get_current_user, require_roles
from backend.app.models.entities import Reservation, User
from backend.app.schemas.dto import (
    ApprovalLogOut,
    ReservationActionRequest,
    ReservationCreate,
    ReservationOut,
)
from backend.app.services.reservation_service import (
    create_reservation,
    execute_reservation_action,
    load_reservation_detail,
    sweep_no_show_reservations,
)
from backend.app.services.safety_service import ensure_utc

router = APIRouter(prefix="/reservations", tags=["仪器预约与审批"])


def _serialize_reservation(r: Reservation) -> ReservationOut:
    return ReservationOut(
        id=r.id,
        user_id=r.user_id,
        user_name=r.user.full_name if r.user else "",
        instrument_id=r.instrument_id,
        instrument_code=r.instrument.code if r.instrument else "",
        instrument_name=r.instrument.name if r.instrument else "",
        risk_level=r.instrument.risk_level if r.instrument else "",
        lab_room=r.instrument.lab_room if r.instrument else "",
        start_time=ensure_utc(r.start_time),
        end_time=ensure_utc(r.end_time),
        purpose=r.purpose,
        status=r.status,
        version=r.version,
        checkin_at=ensure_utc(r.checkin_at) if r.checkin_at else None,
        checkout_at=ensure_utc(r.checkout_at) if r.checkout_at else None,
        affected_by_maintenance=r.affected_by_maintenance,
        maintenance_notice=r.maintenance_notice,
        reject_reason=r.reject_reason,
        created_at=ensure_utc(r.created_at),
        updated_at=ensure_utc(r.updated_at),
        approval_logs=[
            ApprovalLogOut(
                id=lg.id,
                approver_id=lg.approver_id,
                stage=lg.stage,
                decision=lg.decision,
                comment=lg.comment,
                created_at=ensure_utc(lg.created_at),
            )
            for lg in sorted(r.approval_logs, key=lambda x: x.id)
        ],
    )


@router.post("", response_model=ReservationOut, status_code=status.HTTP_201_CREATED)
def submit_reservation(
    payload: ReservationCreate,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    res = create_reservation(
        db,
        current_user,
        payload.instrument_id,
        payload.start_time,
        payload.end_time,
        payload.purpose,
        ip_address=request.client.host if request.client else "127.0.0.1",
    )
    return _serialize_reservation(res)


@router.get("", response_model=list[ReservationOut])
def list_reservations(
    scope: str = Query(default="mine", pattern="^(mine|pending|all)$"),
    status_filter: str | None = Query(default=None, alias="status"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    stmt = (
        select(Reservation)
        .options(
            selectinload(Reservation.user),
            selectinload(Reservation.instrument),
            selectinload(Reservation.approval_logs),
        )
        .order_by(desc(Reservation.created_at), desc(Reservation.id))
    )

    if scope == "mine":
        stmt = stmt.where(Reservation.user_id == current_user.id)
    elif scope == "pending":
        if current_user.role == UserRole.MENTOR.value:
            stmt = stmt.where(Reservation.status == "PENDING_MENTOR")
        elif current_user.role == UserRole.LAB_ADMIN.value:
            stmt = stmt.where(Reservation.status == "PENDING_ADMIN")
        elif current_user.role == UserRole.SYS_ADMIN.value:
            stmt = stmt.where(Reservation.status.in_(("PENDING_MENTOR", "PENDING_ADMIN")))
        else:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail={"code": "PERMISSION_DENIED", "message": "学生角色无审批队列权限"},
            )
    else:  # all
        if current_user.role not in (UserRole.MENTOR.value, UserRole.LAB_ADMIN.value, UserRole.SYS_ADMIN.value):
            stmt = stmt.where(Reservation.user_id == current_user.id)

    if status_filter:
        stmt = stmt.where(Reservation.status == status_filter)

    rows = db.execute(stmt.limit(200)).scalars().all()
    return [_serialize_reservation(r) for r in rows]


@router.get("/{reservation_id}", response_model=ReservationOut)
def get_reservation(
    reservation_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    r = load_reservation_detail(db, reservation_id)
    if current_user.role == UserRole.STUDENT.value and r.user_id != current_user.id:
        raise HTTPException(status_code=403, detail={"code": "PERMISSION_DENIED", "message": "无权查看他人预约"})
    return _serialize_reservation(r)


@router.post("/{reservation_id}/action", response_model=ReservationOut)
def do_reservation_action(
    reservation_id: int,
    payload: ReservationActionRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    updated = execute_reservation_action(
        db,
        reservation_id,
        current_user,
        payload.action,
        comment=payload.comment,
        ip_address=request.client.host if request.client else "127.0.0.1",
    )
    return _serialize_reservation(updated)


@router.post("/sweep-no-show")
def trigger_no_show_sweep(
    request: Request,
    admin: User = Depends(require_roles(UserRole.LAB_ADMIN, UserRole.SYS_ADMIN)),
    db: Session = Depends(get_db),
):
    return sweep_no_show_reservations(
        db,
        admin,
        ip_address=request.client.host if request.client else "127.0.0.1",
    )
