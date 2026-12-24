"""核心预约引擎：安全资质核验、信用分门禁、高并发防超订事务控制、FSM 驱动与爽约释放。"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from fastapi import HTTPException, status
from sqlalchemy import and_, select, update
from sqlalchemy.orm import Session, selectinload

from backend.app.core.audit import record_audit
from backend.app.core.config import get_settings
from backend.app.core.database import begin_write_transaction
from backend.app.models.entities import (
    ACTIVE_RESERVATION_STATUSES,
    ApprovalLog,
    Instrument,
    InstrumentStatus,
    MaintenanceTicket,
    Reservation,
    ReservationStatus,
    RiskLevel,
    TicketStatus,
    User,
)
from backend.app.services.fsm import resolve_transition
from backend.app.services.safety_service import ensure_utc, get_highest_valid_safety_level


def _check_reservation_preconditions(
    db: Session,
    user: User,
    instrument: Instrument,
    start_utc: datetime,
    end_utc: datetime,
    now_utc: datetime,
) -> None:
    settings = get_settings()
    if end_utc <= start_utc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"code": "INVALID_TIME_RANGE", "message": "结束时间必须晚于开始时间"},
        )
    if start_utc < now_utc - timedelta(minutes=5):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"code": "TIME_IN_PAST", "message": "预约开始时间不能早于当前时间"},
        )
    duration_minutes = (end_utc - start_utc).total_seconds() / 60.0
    if duration_minutes > instrument.max_duration_minutes:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "code": "DURATION_EXCEEDED",
                "message": f"单次预约时长 {int(duration_minutes)} 分钟超过该仪器上限 {instrument.max_duration_minutes} 分钟",
            },
        )
    if start_utc > now_utc + timedelta(days=instrument.advance_days):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "code": "ADVANCE_DAYS_EXCEEDED",
                "message": f"该仪器最多支持提前 {instrument.advance_days} 天预约",
            },
        )
    if instrument.status == InstrumentStatus.DISABLED.value:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={"code": "INSTRUMENT_DISABLED", "message": "该仪器已停用，暂不可预约"},
        )

    # 安全准入资质校验（学生/导师/管理员均按仪器等级严格准入，系统管理员除外）
    if user.role != "sys_admin":
        highest = get_highest_valid_safety_level(db, user.id, now=now_utc)
        if highest < instrument.required_safety_level:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail={
                    "code": "SAFETY_QUALIFICATION_REQUIRED",
                    "message": f"需持有有效的 L{instrument.required_safety_level} 安全准入资质（当前最高 L{highest}）",
                    "required_level": instrument.required_safety_level,
                    "current_level": highest,
                },
            )

    # CR-02：信用分低于阈值禁止预约高危设备
    if (
        instrument.risk_level == RiskLevel.L3_HAZARDOUS.value
        and user.credit_score < settings.min_credit_for_hazardous
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={
                "code": "INSUFFICIENT_CREDIT_SCORE",
                "message": f"当前信用分 {user.credit_score} 低于高危仪器准入门槛 {settings.min_credit_for_hazardous}",
            },
        )


def _initial_status_by_risk(risk_level: str) -> str:
    """CR-01：按仪器风险等级确定初始审批状态。"""
    if risk_level == RiskLevel.L1_NORMAL.value:
        return ReservationStatus.APPROVED.value
    if risk_level == RiskLevel.L2_VALUABLE.value:
        return ReservationStatus.PENDING_ADMIN.value
    return ReservationStatus.PENDING_MENTOR.value


def create_reservation(
    db: Session,
    user: User,
    instrument_id: int,
    start_time: datetime,
    end_time: datetime,
    purpose: str,
    ip_address: str = "127.0.0.1",
) -> Reservation:
    """高并发安全预约创建：排他写事务 + 乐观锁 version 校验 + 半开区间重叠检测。"""
    now_utc = datetime.now(UTC).replace(microsecond=0)
    start_utc = ensure_utc(start_time).replace(microsecond=0)
    end_utc = ensure_utc(end_time).replace(microsecond=0)

    # 预检查（减少事务持有时间）
    inst_preview = db.get(Instrument, instrument_id)
    if inst_preview is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"code": "INSTRUMENT_NOT_FOUND", "message": "未找到指定仪器"},
        )
    _check_reservation_preconditions(db, user, inst_preview, start_utc, end_utc, now_utc)

    # 进入排他写事务，确保并发请求严格串行校验重叠并原子递增乐观锁版本
    with begin_write_transaction(db):
        dialect = db.bind.dialect.name if db.bind is not None else "sqlite"
        inst_stmt = (
            select(Instrument)
            .where(Instrument.id == instrument_id)
            .execution_options(populate_existing=True)
        )
        if dialect != "sqlite":
            inst_stmt = inst_stmt.with_for_update()
        instrument = db.execute(inst_stmt).scalar_one_or_none()
        if instrument is None:
            raise HTTPException(status_code=404, detail={"code": "INSTRUMENT_NOT_FOUND", "message": "仪器不存在"})
        if instrument.status == InstrumentStatus.DISABLED.value:
            raise HTTPException(
                status_code=409,
                detail={"code": "INSTRUMENT_DISABLED", "message": "该仪器已停用"},
            )

        observed_version = instrument.version

        # 检查与活跃态预约的半开区间重叠：[existing.start, existing.end) ∩ [new.start, new.end) != ∅
        overlap_res = db.execute(
            select(Reservation.id)
            .where(
                and_(
                    Reservation.instrument_id == instrument_id,
                    Reservation.status.in_(ACTIVE_RESERVATION_STATUSES),
                    Reservation.start_time < end_utc,
                    Reservation.end_time > start_utc,
                )
            )
            .limit(1)
        ).scalar_one_or_none()
        if overlap_res is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail={
                    "code": "TIME_SLOT_CONFLICT",
                    "message": "所选时间段与已有预约冲突，请更换时间片",
                },
            )

        # CR-03：检查与未关闭故障维护窗口的重叠
        overlap_ticket = db.execute(
            select(MaintenanceTicket.id)
            .where(
                and_(
                    MaintenanceTicket.instrument_id == instrument_id,
                    MaintenanceTicket.status.in_((TicketStatus.OPEN.value, TicketStatus.IN_PROGRESS.value)),
                    MaintenanceTicket.window_start.is_not(None),
                    MaintenanceTicket.window_end.is_not(None),
                    MaintenanceTicket.window_start < end_utc,
                    MaintenanceTicket.window_end > start_utc,
                )
            )
            .limit(1)
        ).scalar_one_or_none()
        if overlap_ticket is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail={
                    "code": "MAINTENANCE_WINDOW_CONFLICT",
                    "message": f"所选时间段位于故障维护窗口内（工单 #{overlap_ticket}），请改期",
                },
            )

        # 乐观锁 CAS 更新仪器版本号（双保险：在 PG/MySQL 等多实例部署下同样防竞态）
        cas_result = db.execute(
            update(Instrument)
            .where(and_(Instrument.id == instrument_id, Instrument.version == observed_version))
            .values(version=observed_version + 1)
        )
        if cas_result.rowcount != 1:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail={"code": "CONCURRENT_MODIFICATION", "message": "并发请求冲突，请刷新后重试"},
            )

        init_status = _initial_status_by_risk(instrument.risk_level)
        reservation = Reservation(
            user_id=user.id,
            instrument_id=instrument_id,
            start_time=start_utc,
            end_time=end_utc,
            purpose=purpose.strip(),
            status=init_status,
            version=1,
        )
        db.add(reservation)
        db.flush()

        if init_status == ReservationStatus.APPROVED.value:
            db.add(
                ApprovalLog(
                    reservation_id=reservation.id,
                    approver_id=None,
                    stage="AUTO",
                    decision="APPROVED",
                    comment="L1 普通仪器满足安全资质，系统自动审批通过",
                )
            )

        record_audit(
            db,
            actor_id=user.id,
            actor_name=user.full_name,
            action="RESERVATION_CREATED",
            target_type="reservation",
            target_id=reservation.id,
            before_summary=f"inst={instrument.code},ver={observed_version}",
            after_summary=f"status={init_status},slot={start_utc.isoformat()}~{end_utc.isoformat()}",
            ip_address=ip_address,
        )

    return load_reservation_detail(db, reservation.id)


def load_reservation_detail(db: Session, reservation_id: int) -> Reservation:
    row = db.execute(
        select(Reservation)
        .options(
            selectinload(Reservation.user),
            selectinload(Reservation.instrument),
            selectinload(Reservation.approval_logs),
        )
        .where(Reservation.id == reservation_id)
    ).scalar_one_or_none()
    if row is None:
        raise HTTPException(status_code=404, detail={"code": "RESERVATION_NOT_FOUND", "message": "预约记录不存在"})
    return row


def execute_reservation_action(
    db: Session,
    reservation_id: int,
    actor: User,
    action: str,
    comment: str = "",
    ip_address: str = "127.0.0.1",
) -> Reservation:
    """统一通过 FSM 转换表执行审批、驳回、签到、签退、取消与标记爽约。"""
    settings = get_settings()
    now_utc = datetime.now(UTC).replace(microsecond=0)

    with begin_write_transaction(db):
        res = db.get(Reservation, reservation_id)
        if res is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail={"code": "RESERVATION_NOT_FOUND", "message": "未找到该预约记录"},
            )
        prev_status = res.status
        rule = resolve_transition(
            prev_status,
            action,
            actor.role,
            is_owner=(res.user_id == actor.id),
        )

        # 签到阶段二次动态核验安全资质，防止签发后过期仍上机操作
        if action == "checkin" and actor.role != "sys_admin":
            instrument = db.get(Instrument, res.instrument_id)
            owner = db.get(User, res.user_id)
            if instrument is not None and owner is not None and owner.role != "sys_admin":
                highest = get_highest_valid_safety_level(db, owner.id, now=now_utc)
                if highest < instrument.required_safety_level:
                    raise HTTPException(
                        status_code=status.HTTP_403_FORBIDDEN,
                        detail={
                            "code": "SAFETY_QUALIFICATION_EXPIRED",
                            "message": f"签到失败：预约人安全准入资质已过期或等级不足（需 L{instrument.required_safety_level}）",
                        },
                    )

        res.status = rule.next_status.value
        res.version += 1
        res.updated_at = now_utc

        if action == "checkin":
            res.checkin_at = now_utc
        elif action == "checkout":
            res.checkout_at = now_utc
        elif action in ("mentor_reject", "admin_reject"):
            res.reject_reason = comment.strip() or "未通过审批"
        elif action == "mark_no_show":
            owner = db.get(User, res.user_id)
            if owner is not None:
                owner.credit_score = max(0, owner.credit_score - settings.no_show_credit_penalty)

        if rule.approval_stage and rule.approval_decision:
            db.add(
                ApprovalLog(
                    reservation_id=res.id,
                    approver_id=actor.id,
                    stage=rule.approval_stage,
                    decision=rule.approval_decision,
                    comment=comment.strip() or ("同意使用" if rule.approval_decision == "APPROVED" else "驳回"),
                )
            )

        record_audit(
            db,
            actor_id=actor.id,
            actor_name=actor.full_name,
            action=f"RESERVATION_{action.upper()}",
            target_type="reservation",
            target_id=res.id,
            before_summary=f"status={prev_status}",
            after_summary=f"status={res.status},comment={comment.strip()[:80]}",
            ip_address=ip_address,
        )

    return load_reservation_detail(db, reservation_id)


def sweep_no_show_reservations(
    db: Session,
    actor: User,
    now: datetime | None = None,
    ip_address: str = "127.0.0.1",
) -> dict:
    """CR-02：批量扫描逾期超过宽限期未签到的已批准预约，自动释放时段并扣减信用分。"""
    settings = get_settings()
    ref = ensure_utc(now or datetime.now(UTC)).replace(microsecond=0)
    cutoff = ref - timedelta(minutes=settings.no_show_grace_minutes)

    released_ids: list[int] = []
    with begin_write_transaction(db):
        overdue = db.execute(
            select(Reservation).where(
                and_(
                    Reservation.status == ReservationStatus.APPROVED.value,
                    Reservation.start_time <= cutoff,
                    Reservation.checkin_at.is_(None),
                )
            )
        ).scalars().all()

        for res in overdue:
            res.status = ReservationStatus.NO_SHOW.value
            res.version += 1
            res.updated_at = ref
            owner = db.get(User, res.user_id)
            if owner is not None:
                before_score = owner.credit_score
                owner.credit_score = max(0, before_score - settings.no_show_credit_penalty)
                score_note = f"credit:{before_score}->{owner.credit_score}"
            else:
                score_note = "credit:unknown"
            released_ids.append(res.id)
            record_audit(
                db,
                actor_id=actor.id,
                actor_name=actor.full_name,
                action="RESERVATION_AUTO_NO_SHOW",
                target_type="reservation",
                target_id=res.id,
                before_summary="status=APPROVED",
                after_summary=f"status=NO_SHOW,{score_note}",
                ip_address=ip_address,
            )

    return {
        "checked_at": ref.isoformat(),
        "grace_minutes": settings.no_show_grace_minutes,
        "released_count": len(released_ids),
        "released_reservation_ids": released_ids,
    }
