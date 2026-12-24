"""高并发防超订测试：多线程同时争抢同一仪器同一时间段。"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import timedelta
from threading import Barrier

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import sessionmaker

from backend.app.models.entities import Reservation
from backend.app.services.reservation_service import create_reservation


@pytest.mark.parametrize("concurrency", [20, 50])
def test_concurrent_same_slot_exactly_one_succeeds(test_db_engine, seeded, concurrency):
    """使用 Barrier 对齐线程发车瞬间，严格验证仅 1 条成功、其余全部 409 冲突且 DB 无超订。"""
    Session = sessionmaker(bind=test_db_engine, autoflush=False, autocommit=False, expire_on_commit=False)
    now = seeded["now"]
    start = now + timedelta(hours=20)
    end = start + timedelta(hours=2)
    user_id = seeded["student"].id
    inst_id = seeded["inst_l1"].id
    barrier = Barrier(concurrency)

    def _worker(_idx: int):
        db = Session()
        try:
            from backend.app.models.entities import User

            u = db.get(User, user_id)
            barrier.wait(timeout=15)
            create_reservation(db, u, inst_id, start, end, purpose="并发抢占压测")
            return 201
        except Exception as exc:
            status_code = getattr(exc, "status_code", 500)
            return status_code
        finally:
            db.close()

    results = []
    with ThreadPoolExecutor(max_workers=concurrency) as pool:
        futs = [pool.submit(_worker, i) for i in range(concurrency)]
        for f in as_completed(futs):
            results.append(f.result())

    assert results.count(201) == 1, f"期望仅 1 次成功，实际状态分布: {results}"
    assert results.count(409) == concurrency - 1, f"期望 {concurrency - 1} 次 409 冲突，实际: {results}"

    with Session() as verify_db:
        cnt = verify_db.execute(
            select(func.count(Reservation.id)).where(
                Reservation.instrument_id == inst_id,
                Reservation.start_time == start,
            )
        ).scalar()
        assert cnt == 1
