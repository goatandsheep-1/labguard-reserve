"""基于 SHA-256 哈希链的防篡改操作审计日志工具。"""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import desc, select
from sqlalchemy.orm import Session

GENESIS_HASH = "0" * 64


def _compute_record_hash(
    prev_hash: str,
    actor_id: int | None,
    actor_name: str,
    action: str,
    target_type: str,
    target_id: str,
    before_summary: str,
    after_summary: str,
    ip_address: str,
    created_at_iso: str,
) -> str:
    payload = {
        "prev_hash": prev_hash,
        "actor_id": actor_id,
        "actor_name": actor_name,
        "action": action,
        "target_type": target_type,
        "target_id": target_id,
        "before_summary": before_summary,
        "after_summary": after_summary,
        "ip_address": ip_address,
        "created_at": created_at_iso,
    }
    canonical = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def record_audit(
    db: Session,
    *,
    actor_id: int | None,
    actor_name: str,
    action: str,
    target_type: str,
    target_id: str | int,
    before_summary: str = "",
    after_summary: str = "",
    ip_address: str = "127.0.0.1",
) -> Any:
    """在当前事务内追加一条带哈希链指针的审计日志。"""
    from backend.app.models.entities import AuditLog

    latest = db.execute(select(AuditLog).order_by(desc(AuditLog.id)).limit(1)).scalar_one_or_none()
    prev_hash = latest.record_hash if latest is not None else GENESIS_HASH
    now = datetime.now(UTC).replace(microsecond=0)
    now_iso = now.isoformat()
    target_id_str = str(target_id)
    record_hash = _compute_record_hash(
        prev_hash=prev_hash,
        actor_id=actor_id,
        actor_name=actor_name,
        action=action,
        target_type=target_type,
        target_id=target_id_str,
        before_summary=before_summary,
        after_summary=after_summary,
        ip_address=ip_address,
        created_at_iso=now_iso,
    )
    entry = AuditLog(
        actor_id=actor_id,
        actor_name=actor_name,
        action=action,
        target_type=target_type,
        target_id=target_id_str,
        before_summary=before_summary,
        after_summary=after_summary,
        ip_address=ip_address,
        prev_hash=prev_hash,
        record_hash=record_hash,
        created_at=now,
    )
    db.add(entry)
    db.flush()
    return entry


def verify_audit_chain(db: Session) -> dict[str, Any]:
    """逐条重算并验证审计日志哈希链完整性。"""
    from backend.app.models.entities import AuditLog

    rows = db.execute(select(AuditLog).order_by(AuditLog.id.asc())).scalars().all()
    expected_prev = GENESIS_HASH
    for idx, row in enumerate(rows, start=1):
        created_at = row.created_at
        if created_at.tzinfo is None:
            created_at = created_at.replace(tzinfo=UTC)
        created_iso = created_at.replace(microsecond=0).isoformat()
        if row.prev_hash != expected_prev:
            return {
                "valid": False,
                "total_records": len(rows),
                "verified_records": idx - 1,
                "broken_log_id": row.id,
                "reason": "前驱哈希指针断裂（可能存在中间删除或插入）",
            }
        recomputed = _compute_record_hash(
            prev_hash=row.prev_hash,
            actor_id=row.actor_id,
            actor_name=row.actor_name,
            action=row.action,
            target_type=row.target_type,
            target_id=row.target_id,
            before_summary=row.before_summary,
            after_summary=row.after_summary,
            ip_address=row.ip_address,
            created_at_iso=created_iso,
        )
        if recomputed != row.record_hash:
            return {
                "valid": False,
                "total_records": len(rows),
                "verified_records": idx - 1,
                "broken_log_id": row.id,
                "reason": "记录摘要不匹配（内容可能被篡改）",
            }
        expected_prev = row.record_hash

    return {
        "valid": True,
        "total_records": len(rows),
        "verified_records": len(rows),
        "broken_log_id": None,
        "head_hash": expected_prev,
        "reason": "全部审计记录哈希链完整一致",
    }
