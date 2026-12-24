"""故障报修与维护窗口联动服务（CR-03）。"""

from __future__ import annotations

from datetime import UTC, datetime

from fastapi import HTTPException, status
from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from backend.app.core.audit import record_audit
from backend.app.core.database import begin_write_transaction
from backend.app.models.entities import (
    ACTIVE_RESERVATION_STATUSES,
    Instrument,
    InstrumentStatus,
    MaintenanceTicket,
    Reservation,
    TicketStatus,
    User,
)
from backend.app.services.safety_service import ensure_utc


def create_maintenance_ticket(
    db: Session,
    reporter: User,
    instrument_id: int,
    title: str,
    description: str,
    severity: str,
    window_start: datetime | None,
    window_end: datetime | None,
    ip_address: str = "127.0.0.1",
) -> MaintenanceTicket:
    """创建故障报修工单；若配置维护窗口，自动切换仪器状态并标记受影响预约。"""
    if (window_start is None) != (window_end is None):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"code": "INCOMPLETE_WINDOW", "message": "维护开始与结束时间需同时填写或同时留空"},
        )
    w_start = ensure_utc(window_start).replace(microsecond=0) if window_start else None
    w_end = ensure_utc(window_end).replace(microsecond=0) if window_end else None
    if w_start and w_end and w_end <= w_start:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"code": "INVALID_WINDOW", "message": "维护结束时间必须晚于开始时间"},
        )

    with begin_write_transaction(db):
        instrument = db.get(Instrument, instrument_id)
        if instrument is None:
            raise HTTPException(status_code=404, detail={"code": "INSTRUMENT_NOT_FOUND", "message": "仪器不存在"})

        affected_count = 0
        if w_start and w_end:
            affected = db.execute(
                select(Reservation).where(
                    and_(
                        Reservation.instrument_id == instrument_id,
                        Reservation.status.in_(ACTIVE_RESERVATION_STATUSES),
                        Reservation.start_time < w_end,
                        Reservation.end_time > w_start,
                    )
                )
            ).scalars().all()
            for res in affected:
                res.affected_by_maintenance = True
                res.maintenance_notice = (
                    f"受故障维护影响（{title}），维护窗口 {w_start.strftime('%m-%d %H:%M')}~{w_end.strftime('%m-%d %H:%M')}，请及时改期"
                )
                affected_count += 1

        ticket = MaintenanceTicket(
            instrument_id=instrument_id,
            reporter_id=reporter.id,
            title=title.strip(),
            description=description.strip(),
            severity=severity,
            status=TicketStatus.OPEN.value,
            window_start=w_start,
            window_end=w_end,
            affected_reservation_count=affected_count,
        )
        db.add(ticket)
        db.flush()

        # 只要有明确维护窗口或属于高/严重故障，立即将仪器设为维护中
        if (w_start and w_end) or severity in ("HIGH", "CRITICAL"):
            instrument.status = InstrumentStatus.MAINTENANCE.value
            instrument.version += 1

        record_audit(
            db,
            actor_id=reporter.id,
            actor_name=reporter.full_name,
            action="TICKET_CREATED",
            target_type="maintenance_ticket",
            target_id=ticket.id,
            before_summary=f"inst={instrument.code}",
            after_summary=f"severity={severity},affected_reservations={affected_count}",
            ip_address=ip_address,
        )

    db.refresh(ticket)
    return ticket


def update_ticket_status(
    db: Session,
    ticket_id: int,
    actor: User,
    new_status: str,
    resolution_note: str = "",
    ip_address: str = "127.0.0.1",
) -> MaintenanceTicket:
    """更新故障工单状态；全部工单解决后自动恢复仪器 AVAILABLE 状态。"""
    now_utc = datetime.now(UTC).replace(microsecond=0)
    with begin_write_transaction(db):
        ticket = db.get(MaintenanceTicket, ticket_id)
        if ticket is None:
            raise HTTPException(status_code=404, detail={"code": "TICKET_NOT_FOUND", "message": "工单不存在"})
        prev_status = ticket.status
        ticket.status = new_status
        ticket.assignee_id = actor.id
        if resolution_note.strip():
            ticket.resolution_note = resolution_note.strip()
        if new_status in (TicketStatus.RESOLVED.value, TicketStatus.CLOSED.value):
            ticket.resolved_at = now_utc

        instrument = db.get(Instrument, ticket.instrument_id)
        if instrument is not None:
            if new_status in (TicketStatus.RESOLVED.value, TicketStatus.CLOSED.value):
                remaining = db.execute(
                    select(MaintenanceTicket.id)
                    .where(
                        and_(
                            MaintenanceTicket.instrument_id == instrument.id,
                            MaintenanceTicket.id != ticket.id,
                            MaintenanceTicket.status.in_((TicketStatus.OPEN.value, TicketStatus.IN_PROGRESS.value)),
                        )
                    )
                    .limit(1)
                ).scalar_one_or_none()
                if remaining is None and instrument.status == InstrumentStatus.MAINTENANCE.value:
                    instrument.status = InstrumentStatus.AVAILABLE.value
                    instrument.version += 1
            elif new_status == TicketStatus.IN_PROGRESS.value:
                instrument.status = InstrumentStatus.MAINTENANCE.value
                instrument.version += 1

        record_audit(
            db,
            actor_id=actor.id,
            actor_name=actor.full_name,
            action="TICKET_STATUS_UPDATED",
            target_type="maintenance_ticket",
            target_id=ticket.id,
            before_summary=f"status={prev_status}",
            after_summary=f"status={new_status},note={resolution_note.strip()[:80]}",
            ip_address=ip_address,
        )

    db.refresh(ticket)
    return ticket
