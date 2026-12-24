"""LabGuard Reserve 9 张核心关系型 ORM 实体模型。"""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.app.core.database import Base


def utc_now() -> datetime:
    return datetime.now(UTC).replace(microsecond=0)


class RiskLevel(StrEnum):
    L1_NORMAL = "L1_NORMAL"
    L2_VALUABLE = "L2_VALUABLE"
    L3_HAZARDOUS = "L3_HAZARDOUS"


class InstrumentStatus(StrEnum):
    AVAILABLE = "AVAILABLE"
    MAINTENANCE = "MAINTENANCE"
    DISABLED = "DISABLED"


class ReservationStatus(StrEnum):
    PENDING_MENTOR = "PENDING_MENTOR"
    PENDING_ADMIN = "PENDING_ADMIN"
    APPROVED = "APPROVED"
    IN_USE = "IN_USE"
    COMPLETED = "COMPLETED"
    REJECTED = "REJECTED"
    CANCELLED = "CANCELLED"
    NO_SHOW = "NO_SHOW"


ACTIVE_RESERVATION_STATUSES = (
    ReservationStatus.PENDING_MENTOR.value,
    ReservationStatus.PENDING_ADMIN.value,
    ReservationStatus.APPROVED.value,
    ReservationStatus.IN_USE.value,
)


class TicketSeverity(StrEnum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    CRITICAL = "CRITICAL"


class TicketStatus(StrEnum):
    OPEN = "OPEN"
    IN_PROGRESS = "IN_PROGRESS"
    RESOLVED = "RESOLVED"
    CLOSED = "CLOSED"


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    student_or_staff_no: Mapped[str] = mapped_column(String(32), unique=True, index=True)
    username: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    full_name: Mapped[str] = mapped_column(String(64))
    password_hash: Mapped[str] = mapped_column(String(256))
    role: Mapped[str] = mapped_column(String(24), default="student", index=True)
    lab_group: Mapped[str] = mapped_column(String(64), default="智能科学与技术学院")
    phone_masked: Mapped[str] = mapped_column(String(24), default="")
    credit_score: Mapped[int] = mapped_column(Integer, default=100)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)

    qualifications: Mapped[list[SafetyQualification]] = relationship(back_populates="user")
    reservations: Mapped[list[Reservation]] = relationship(back_populates="user")


class Instrument(Base):
    __tablename__ = "instruments"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(32), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(128), index=True)
    model: Mapped[str] = mapped_column(String(128), default="")
    lab_room: Mapped[str] = mapped_column(String(64), index=True)
    category: Mapped[str] = mapped_column(String(64), index=True)
    risk_level: Mapped[str] = mapped_column(String(24), default=RiskLevel.L1_NORMAL.value, index=True)
    status: Mapped[str] = mapped_column(String(24), default=InstrumentStatus.AVAILABLE.value, index=True)
    required_safety_level: Mapped[int] = mapped_column(Integer, default=1)
    max_duration_minutes: Mapped[int] = mapped_column(Integer, default=240)
    advance_days: Mapped[int] = mapped_column(Integer, default=14)
    description: Mapped[str] = mapped_column(Text, default="")
    version: Mapped[int] = mapped_column(Integer, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)

    reservations: Mapped[list[Reservation]] = relationship(back_populates="instrument")
    tickets: Mapped[list[MaintenanceTicket]] = relationship(back_populates="instrument")


class SafetyQuestion(Base):
    __tablename__ = "safety_questions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    safety_level: Mapped[int] = mapped_column(Integer, index=True)
    question_text: Mapped[str] = mapped_column(Text)
    options_json: Mapped[str] = mapped_column(Text)
    correct_option: Mapped[str] = mapped_column(String(8))
    explanation: Mapped[str] = mapped_column(Text, default="")


class SafetyAttempt(Base):
    __tablename__ = "safety_attempts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    target_level: Mapped[int] = mapped_column(Integer)
    score: Mapped[int] = mapped_column(Integer)
    correct_count: Mapped[int] = mapped_column(Integer, default=0)
    total_count: Mapped[int] = mapped_column(Integer, default=0)
    passed: Mapped[bool] = mapped_column(Boolean, default=False)
    submitted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class SafetyQualification(Base):
    __tablename__ = "safety_qualifications"
    __table_args__ = (Index("ix_qual_user_level", "user_id", "safety_level"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    safety_level: Mapped[int] = mapped_column(Integer)
    cert_no: Mapped[str] = mapped_column(String(64), unique=True)
    issued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    is_revoked: Mapped[bool] = mapped_column(Boolean, default=False)

    user: Mapped[User] = relationship(back_populates="qualifications")


class Reservation(Base):
    __tablename__ = "reservations"
    __table_args__ = (
        Index("ix_res_inst_time_status", "instrument_id", "start_time", "end_time", "status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    instrument_id: Mapped[int] = mapped_column(ForeignKey("instruments.id", ondelete="CASCADE"), index=True)
    start_time: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    end_time: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    purpose: Mapped[str] = mapped_column(String(256))
    status: Mapped[str] = mapped_column(String(24), default=ReservationStatus.PENDING_ADMIN.value, index=True)
    version: Mapped[int] = mapped_column(Integer, default=1)
    checkin_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    checkout_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    affected_by_maintenance: Mapped[bool] = mapped_column(Boolean, default=False)
    maintenance_notice: Mapped[str] = mapped_column(String(256), default="")
    reject_reason: Mapped[str] = mapped_column(String(256), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now)

    user: Mapped[User] = relationship(back_populates="reservations")
    instrument: Mapped[Instrument] = relationship(back_populates="reservations")
    approval_logs: Mapped[list[ApprovalLog]] = relationship(back_populates="reservation")


class ApprovalLog(Base):
    __tablename__ = "approval_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    reservation_id: Mapped[int] = mapped_column(ForeignKey("reservations.id", ondelete="CASCADE"), index=True)
    approver_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    stage: Mapped[str] = mapped_column(String(16))  # AUTO / MENTOR / ADMIN
    decision: Mapped[str] = mapped_column(String(16))  # APPROVED / REJECTED
    comment: Mapped[str] = mapped_column(String(256), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)

    reservation: Mapped[Reservation] = relationship(back_populates="approval_logs")


class MaintenanceTicket(Base):
    __tablename__ = "maintenance_tickets"
    __table_args__ = (Index("ix_ticket_inst_window", "instrument_id", "window_start", "window_end"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    instrument_id: Mapped[int] = mapped_column(ForeignKey("instruments.id", ondelete="CASCADE"), index=True)
    reporter_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    assignee_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    title: Mapped[str] = mapped_column(String(128))
    description: Mapped[str] = mapped_column(Text, default="")
    severity: Mapped[str] = mapped_column(String(16), default=TicketSeverity.MEDIUM.value)
    status: Mapped[str] = mapped_column(String(16), default=TicketStatus.OPEN.value, index=True)
    window_start: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    window_end: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    affected_reservation_count: Mapped[int] = mapped_column(Integer, default=0)
    resolution_note: Mapped[str] = mapped_column(String(256), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    instrument: Mapped[Instrument] = relationship(back_populates="tickets")


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    actor_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    actor_name: Mapped[str] = mapped_column(String(64), default="SYSTEM")
    action: Mapped[str] = mapped_column(String(64), index=True)
    target_type: Mapped[str] = mapped_column(String(32), index=True)
    target_id: Mapped[str] = mapped_column(String(64))
    before_summary: Mapped[str] = mapped_column(String(256), default="")
    after_summary: Mapped[str] = mapped_column(String(256), default="")
    ip_address: Mapped[str] = mapped_column(String(64), default="127.0.0.1")
    prev_hash: Mapped[str] = mapped_column(String(64))
    record_hash: Mapped[str] = mapped_column(String(64), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, index=True)
