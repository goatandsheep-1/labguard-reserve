"""仪器目录、多维检索、CRUD 与周视图时间片占用 API 路由。"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from backend.app.core.audit import record_audit
from backend.app.core.database import get_db
from backend.app.core.security import UserRole, get_current_user, require_roles
from backend.app.models.entities import (
    ACTIVE_RESERVATION_STATUSES,
    Instrument,
    MaintenanceTicket,
    Reservation,
    TicketStatus,
    User,
)
from backend.app.schemas.dto import InstrumentCreate, InstrumentOut, InstrumentUpdate, SlotItem
from backend.app.services.safety_service import ensure_utc

router = APIRouter(prefix="/instruments", tags=["仪器目录与时间片"])


@router.get("", response_model=list[InstrumentOut])
def list_instruments(
    keyword: str | None = Query(default=None, max_length=64),
    risk_level: str | None = Query(default=None),
    lab_room: str | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
):
    stmt = select(Instrument)
    if keyword:
        like_pat = f"%{keyword.strip()}%"
        stmt = stmt.where(
            or_(
                Instrument.name.ilike(like_pat),
                Instrument.code.ilike(like_pat),
                Instrument.category.ilike(like_pat),
                Instrument.lab_room.ilike(like_pat),
            )
        )
    if risk_level:
        stmt = stmt.where(Instrument.risk_level == risk_level)
    if lab_room:
        stmt = stmt.where(Instrument.lab_room == lab_room)
    if status_filter:
        stmt = stmt.where(Instrument.status == status_filter)
    rows = db.execute(stmt.order_by(Instrument.code.asc())).scalars().all()
    return rows


@router.get("/{instrument_id}", response_model=InstrumentOut)
def get_instrument(
    instrument_id: int,
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
):
    inst = db.get(Instrument, instrument_id)
    if inst is None:
        raise HTTPException(status_code=404, detail={"code": "INSTRUMENT_NOT_FOUND", "message": "未找到该仪器"})
    return inst


@router.post("", response_model=InstrumentOut, status_code=status.HTTP_201_CREATED)
def create_instrument(
    payload: InstrumentCreate,
    request: Request,
    admin: User = Depends(require_roles(UserRole.LAB_ADMIN, UserRole.SYS_ADMIN)),
    db: Session = Depends(get_db),
):
    dup = db.execute(select(Instrument).where(Instrument.code == payload.code.strip())).scalar_one_or_none()
    if dup is not None:
        raise HTTPException(status_code=409, detail={"code": "INSTRUMENT_CODE_EXISTS", "message": "仪器编号已存在"})
    inst = Instrument(**payload.model_dump())
    db.add(inst)
    db.flush()
    record_audit(
        db,
        actor_id=admin.id,
        actor_name=admin.full_name,
        action="INSTRUMENT_CREATED",
        target_type="instrument",
        target_id=inst.id,
        after_summary=f"code={inst.code},risk={inst.risk_level},safety=L{inst.required_safety_level}",
        ip_address=request.client.host if request.client else "127.0.0.1",
    )
    db.commit()
    db.refresh(inst)
    return inst


@router.patch("/{instrument_id}", response_model=InstrumentOut)
def update_instrument(
    instrument_id: int,
    payload: InstrumentUpdate,
    request: Request,
    admin: User = Depends(require_roles(UserRole.LAB_ADMIN, UserRole.SYS_ADMIN)),
    db: Session = Depends(get_db),
):
    inst = db.get(Instrument, instrument_id)
    if inst is None:
        raise HTTPException(status_code=404, detail={"code": "INSTRUMENT_NOT_FOUND", "message": "仪器不存在"})
    before = f"status={inst.status},safety=L{inst.required_safety_level}"
    updates = payload.model_dump(exclude_unset=True)
    for key, val in updates.items():
        setattr(inst, key, val)
    inst.version += 1
    record_audit(
        db,
        actor_id=admin.id,
        actor_name=admin.full_name,
        action="INSTRUMENT_UPDATED",
        target_type="instrument",
        target_id=inst.id,
        before_summary=before,
        after_summary=f"status={inst.status},safety=L{inst.required_safety_level}",
        ip_address=request.client.host if request.client else "127.0.0.1",
    )
    db.commit()
    db.refresh(inst)
    return inst


@router.get("/{instrument_id}/slots", response_model=list[SlotItem])
def get_instrument_slots(
    instrument_id: int,
    start_date: datetime | None = Query(default=None),
    days: int = Query(default=7, ge=1, le=30),
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
):
    """查询指定仪器在时间窗口内的预约占用与故障维护时段，用于前端日历可视化。"""
    inst = db.get(Instrument, instrument_id)
    if inst is None:
        raise HTTPException(status_code=404, detail={"code": "INSTRUMENT_NOT_FOUND", "message": "仪器不存在"})
    base_start = ensure_utc(start_date or datetime.now(UTC)).replace(hour=0, minute=0, second=0, microsecond=0)
    range_end = base_start + timedelta(days=days)

    res_rows = db.execute(
        select(Reservation)
        .where(
            and_(
                Reservation.instrument_id == instrument_id,
                Reservation.status.in_(ACTIVE_RESERVATION_STATUSES),
                Reservation.start_time < range_end,
                Reservation.end_time > base_start,
            )
        )
        .order_by(Reservation.start_time.asc())
    ).scalars().all()

    ticket_rows = db.execute(
        select(MaintenanceTicket)
        .where(
            and_(
                MaintenanceTicket.instrument_id == instrument_id,
                MaintenanceTicket.status.in_((TicketStatus.OPEN.value, TicketStatus.IN_PROGRESS.value)),
                MaintenanceTicket.window_start.is_not(None),
                MaintenanceTicket.window_end.is_not(None),
                MaintenanceTicket.window_start < range_end,
                MaintenanceTicket.window_end > base_start,
            )
        )
        .order_by(MaintenanceTicket.window_start.asc())
    ).scalars().all()

    slots: list[SlotItem] = []
    for r in res_rows:
        slots.append(
            SlotItem(
                slot_type="RESERVATION",
                ref_id=r.id,
                start_time=ensure_utc(r.start_time),
                end_time=ensure_utc(r.end_time),
                status=r.status,
                label=f"预约 #{r.id}（{r.purpose[:16]}）",
            )
        )
    for t in ticket_rows:
        if t.window_start and t.window_end:
            slots.append(
                SlotItem(
                    slot_type="MAINTENANCE",
                    ref_id=t.id,
                    start_time=ensure_utc(t.window_start),
                    end_time=ensure_utc(t.window_end),
                    status=t.status,
                    label=f"维护：{t.title[:16]}",
                )
            )
    slots.sort(key=lambda s: s.start_time)
    return slots
