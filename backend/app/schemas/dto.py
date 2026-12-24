"""Pydantic v2 请求与响应数据传输对象（DTO）。"""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator


class LoginRequest(BaseModel):
    username: str = Field(min_length=2, max_length=64)
    password: str = Field(min_length=4, max_length=128)


class RegisterRequest(BaseModel):
    student_or_staff_no: str = Field(min_length=4, max_length=32)
    username: str = Field(min_length=3, max_length=64)
    full_name: str = Field(min_length=2, max_length=64)
    password: str = Field(min_length=6, max_length=128)
    lab_group: str = Field(default="智能科学与技术学院", max_length=64)
    phone: str = Field(default="", max_length=20)


class RefreshRequest(BaseModel):
    refresh_token: str = Field(min_length=16)


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    student_or_staff_no: str
    username: str
    full_name: str
    role: str
    lab_group: str
    phone_masked: str
    credit_score: int
    is_active: bool
    highest_safety_level: int = 0
    created_at: datetime


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int
    user: UserOut


class UserRoleUpdateRequest(BaseModel):
    role: str = Field(pattern="^(student|mentor|lab_admin|sys_admin)$")
    is_active: bool | None = None
    credit_score: int | None = Field(default=None, ge=0, le=100)


class InstrumentCreate(BaseModel):
    code: str = Field(min_length=2, max_length=32)
    name: str = Field(min_length=2, max_length=128)
    model: str = Field(default="", max_length=128)
    lab_room: str = Field(min_length=2, max_length=64)
    category: str = Field(min_length=2, max_length=64)
    risk_level: str = Field(pattern="^(L1_NORMAL|L2_VALUABLE|L3_HAZARDOUS)$")
    required_safety_level: int = Field(ge=1, le=3)
    max_duration_minutes: int = Field(default=240, ge=30, le=720)
    advance_days: int = Field(default=14, ge=1, le=60)
    description: str = Field(default="", max_length=1000)


class InstrumentUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=128)
    lab_room: str | None = Field(default=None, min_length=2, max_length=64)
    status: str | None = Field(default=None, pattern="^(AVAILABLE|MAINTENANCE|DISABLED)$")
    required_safety_level: int | None = Field(default=None, ge=1, le=3)
    max_duration_minutes: int | None = Field(default=None, ge=30, le=720)
    description: str | None = Field(default=None, max_length=1000)


class InstrumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    name: str
    model: str
    lab_room: str
    category: str
    risk_level: str
    status: str
    required_safety_level: int
    max_duration_minutes: int
    advance_days: int
    description: str
    version: int
    created_at: datetime


class SlotItem(BaseModel):
    slot_type: str  # RESERVATION / MAINTENANCE
    ref_id: int
    start_time: datetime
    end_time: datetime
    status: str
    label: str


class SafetyQuestionOut(BaseModel):
    id: int
    safety_level: int
    question_text: str
    options: list[dict[str, str]]


class SafetyAnswerItem(BaseModel):
    question_id: int
    selected_option: str = Field(min_length=1, max_length=8)


class SafetySubmitRequest(BaseModel):
    target_level: int = Field(ge=1, le=3)
    answers: list[SafetyAnswerItem] = Field(min_length=1)


class SafetyQualificationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    user_id: int
    safety_level: int
    cert_no: str
    issued_at: datetime
    expires_at: datetime
    is_revoked: bool
    is_valid: bool = True


class SafetySubmitResult(BaseModel):
    target_level: int
    score: int
    correct_count: int
    total_count: int
    passed: bool
    pass_threshold: int
    qualification: SafetyQualificationOut | None = None
    wrong_explanations: list[dict[str, str | int]] = []


class ReservationCreate(BaseModel):
    instrument_id: int = Field(gt=0)
    start_time: datetime
    end_time: datetime
    purpose: str = Field(min_length=4, max_length=256)

    @field_validator("end_time")
    @classmethod
    def check_time_order(cls, end_time: datetime, info):
        start_time = info.data.get("start_time")
        if start_time is not None and end_time <= start_time:
            raise ValueError("结束时间必须晚于开始时间")
        return end_time


class ReservationActionRequest(BaseModel):
    action: str = Field(
        pattern="^(mentor_approve|mentor_reject|admin_approve|admin_reject|checkin|checkout|cancel|mark_no_show)$"
    )
    comment: str = Field(default="", max_length=256)


class ApprovalLogOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    approver_id: int | None
    stage: str
    decision: str
    comment: str
    created_at: datetime


class ReservationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    user_id: int
    user_name: str = ""
    instrument_id: int
    instrument_code: str = ""
    instrument_name: str = ""
    risk_level: str = ""
    lab_room: str = ""
    start_time: datetime
    end_time: datetime
    purpose: str
    status: str
    version: int
    checkin_at: datetime | None
    checkout_at: datetime | None
    affected_by_maintenance: bool
    maintenance_notice: str
    reject_reason: str
    created_at: datetime
    updated_at: datetime
    approval_logs: list[ApprovalLogOut] = []


class TicketCreate(BaseModel):
    instrument_id: int = Field(gt=0)
    title: str = Field(min_length=3, max_length=128)
    description: str = Field(default="", max_length=1000)
    severity: str = Field(default="MEDIUM", pattern="^(LOW|MEDIUM|HIGH|CRITICAL)$")
    window_start: datetime | None = None
    window_end: datetime | None = None


class TicketUpdate(BaseModel):
    status: str = Field(pattern="^(OPEN|IN_PROGRESS|RESOLVED|CLOSED)$")
    resolution_note: str = Field(default="", max_length=256)


class TicketOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    instrument_id: int
    instrument_name: str = ""
    instrument_code: str = ""
    reporter_id: int
    reporter_name: str = ""
    assignee_id: int | None
    title: str
    description: str
    severity: str
    status: str
    window_start: datetime | None
    window_end: datetime | None
    affected_reservation_count: int
    resolution_note: str
    created_at: datetime
    resolved_at: datetime | None


class AuditLogOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    actor_id: int | None
    actor_name: str
    action: str
    target_type: str
    target_id: str
    before_summary: str
    after_summary: str
    ip_address: str
    prev_hash: str
    record_hash: str
    created_at: datetime
