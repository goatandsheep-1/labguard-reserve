"""平台运营统计看板 API 路由。"""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app.core.database import get_db
from backend.app.core.security import get_current_user
from backend.app.models.entities import (
    Instrument,
    MaintenanceTicket,
    Reservation,
    SafetyAttempt,
    User,
)

router = APIRouter(prefix="/stats", tags=["运营统计"])


@router.get("/overview")
def stats_overview(
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    total_instruments = db.execute(select(func.count(Instrument.id))).scalar() or 0
    available_instruments = db.execute(
        select(func.count(Instrument.id)).where(Instrument.status == "AVAILABLE")
    ).scalar() or 0
    maintenance_instruments = db.execute(
        select(func.count(Instrument.id)).where(Instrument.status == "MAINTENANCE")
    ).scalar() or 0
    total_users = db.execute(select(func.count(User.id))).scalar() or 0
    total_reservations = db.execute(select(func.count(Reservation.id))).scalar() or 0
    open_tickets = db.execute(
        select(func.count(MaintenanceTicket.id)).where(MaintenanceTicket.status.in_(("OPEN", "IN_PROGRESS")))
    ).scalar() or 0

    status_rows = db.execute(
        select(Reservation.status, func.count(Reservation.id)).group_by(Reservation.status)
    ).all()
    status_distribution = [{"status": s, "count": c} for s, c in status_rows]

    risk_rows = db.execute(
        select(Instrument.risk_level, func.count(Instrument.id)).group_by(Instrument.risk_level)
    ).all()
    risk_distribution = [{"risk_level": r, "count": c} for r, c in risk_rows]

    top_inst_rows = db.execute(
        select(Instrument.name, Instrument.code, func.count(Reservation.id).label("cnt"))
        .outerjoin(Reservation, Reservation.instrument_id == Instrument.id)
        .group_by(Instrument.id)
        .order_by(func.count(Reservation.id).desc())
        .limit(6)
    ).all()
    instrument_usage = [{"name": n, "code": c, "reservations": cnt} for n, c, cnt in top_inst_rows]

    total_attempts = db.execute(select(func.count(SafetyAttempt.id))).scalar() or 0
    passed_attempts = db.execute(
        select(func.count(SafetyAttempt.id)).where(SafetyAttempt.passed.is_(True))
    ).scalar() or 0
    pass_rate = round(passed_attempts * 100.0 / total_attempts, 1) if total_attempts > 0 else 0.0

    avg_credit = db.execute(select(func.avg(User.credit_score))).scalar()
    avg_credit_val = round(float(avg_credit), 1) if avg_credit is not None else 100.0

    return {
        "total_instruments": total_instruments,
        "available_instruments": available_instruments,
        "maintenance_instruments": maintenance_instruments,
        "total_users": total_users,
        "total_reservations": total_reservations,
        "open_tickets": open_tickets,
        "safety_pass_rate": pass_rate,
        "avg_credit_score": avg_credit_val,
        "status_distribution": status_distribution,
        "risk_distribution": risk_distribution,
        "instrument_usage": instrument_usage,
    }
