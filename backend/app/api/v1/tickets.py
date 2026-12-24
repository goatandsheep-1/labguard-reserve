"""故障报修与维护工单联动 API 路由。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request, status
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from backend.app.core.database import get_db
from backend.app.core.security import UserRole, get_current_user, require_roles
from backend.app.models.entities import Instrument, MaintenanceTicket, User
from backend.app.schemas.dto import TicketCreate, TicketOut, TicketUpdate
from backend.app.services.safety_service import ensure_utc
from backend.app.services.ticket_service import create_maintenance_ticket, update_ticket_status

router = APIRouter(prefix="/tickets", tags=["故障报修与维护"])


def _serialize_ticket(db: Session, t: MaintenanceTicket) -> TicketOut:
    inst = db.get(Instrument, t.instrument_id)
    reporter = db.get(User, t.reporter_id)
    return TicketOut(
        id=t.id,
        instrument_id=t.instrument_id,
        instrument_name=inst.name if inst else "",
        instrument_code=inst.code if inst else "",
        reporter_id=t.reporter_id,
        reporter_name=reporter.full_name if reporter else "",
        assignee_id=t.assignee_id,
        title=t.title,
        description=t.description,
        severity=t.severity,
        status=t.status,
        window_start=ensure_utc(t.window_start) if t.window_start else None,
        window_end=ensure_utc(t.window_end) if t.window_end else None,
        affected_reservation_count=t.affected_reservation_count,
        resolution_note=t.resolution_note,
        created_at=ensure_utc(t.created_at),
        resolved_at=ensure_utc(t.resolved_at) if t.resolved_at else None,
    )


@router.get("", response_model=list[TicketOut])
def list_tickets(
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rows = db.execute(select(MaintenanceTicket).order_by(desc(MaintenanceTicket.created_at), desc(MaintenanceTicket.id))).scalars().all()
    return [_serialize_ticket(db, t) for t in rows]


@router.post("", response_model=TicketOut, status_code=status.HTTP_201_CREATED)
def submit_ticket(
    payload: TicketCreate,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ticket = create_maintenance_ticket(
        db,
        current_user,
        payload.instrument_id,
        payload.title,
        payload.description,
        payload.severity,
        payload.window_start,
        payload.window_end,
        ip_address=request.client.host if request.client else "127.0.0.1",
    )
    return _serialize_ticket(db, ticket)


@router.patch("/{ticket_id}", response_model=TicketOut)
def patch_ticket(
    ticket_id: int,
    payload: TicketUpdate,
    request: Request,
    admin: User = Depends(require_roles(UserRole.LAB_ADMIN, UserRole.SYS_ADMIN)),
    db: Session = Depends(get_db),
):
    ticket = update_ticket_status(
        db,
        ticket_id,
        admin,
        payload.status,
        payload.resolution_note,
        ip_address=request.client.host if request.client else "127.0.0.1",
    )
    return _serialize_ticket(db, ticket)
