"""高并发防超订对比实验与核心接口吞吐/延迟压测脚本（100% 真实运行产出）。"""

from __future__ import annotations

import csv
import json
import math
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import UTC, datetime, timedelta
from pathlib import Path
from threading import Barrier

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient
from sqlalchemy import and_, create_engine, event, func, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import NullPool

from backend.app.core.database import Base, get_db
from backend.app.core.security import UserRole, create_token, hash_password
from backend.app.main import create_app
from backend.app.models.entities import (
    ACTIVE_RESERVATION_STATUSES,
    Instrument,
    InstrumentStatus,
    Reservation,
    ReservationStatus,
    RiskLevel,
    SafetyQualification,
    User,
)
from backend.app.services.reservation_service import create_reservation


def _percentile(values: list[float], p: float) -> float:
    if not values:
        return 0.0
    sorted_v = sorted(values)
    k = (len(sorted_v) - 1) * (p / 100.0)
    f = math.floor(k)
    c = math.ceil(k)
    if f == c:
        return round(sorted_v[int(k)], 2)
    return round(sorted_v[f] + (sorted_v[c] - sorted_v[f]) * (k - f), 2)


def _make_isolated_engine(db_path: Path):
    engine = create_engine(
        f"sqlite:///{db_path.as_posix()}",
        connect_args={"check_same_thread": False, "timeout": 30},
        future=True,
        poolclass=NullPool,
    )

    @event.listens_for(engine, "connect")
    def _set_pragma(conn, _rec):
        cur = conn.cursor()
        cur.execute("PRAGMA journal_mode=WAL;")
        cur.execute("PRAGMA foreign_keys=ON;")
        cur.execute("PRAGMA busy_timeout=15000;")
        cur.close()

    Base.metadata.create_all(bind=engine)
    return engine


def _seed_bench_db(Session):
    now = datetime.now(UTC).replace(minute=0, second=0, microsecond=0)
    with Session() as db:
        u = User(
            student_or_staff_no="B001",
            username="bench_user",
            full_name="压测用户",
            password_hash=hash_password("Bench@2026", iterations=5_000),
            role=UserRole.STUDENT.value,
            credit_score=100,
        )
        db.add(u)
        db.flush()
        db.add(
            SafetyQualification(
                user_id=u.id,
                safety_level=3,
                cert_no="BENCH-CERT-L3",
                issued_at=now - timedelta(days=1),
                expires_at=now + timedelta(days=180),
            )
        )
        inst = Instrument(
            code="BENCH-01",
            name="压测用算力节点",
            model="A100",
            lab_room="308",
            category="算力",
            risk_level=RiskLevel.L1_NORMAL.value,
            status=InstrumentStatus.AVAILABLE.value,
            required_safety_level=1,
            max_duration_minutes=240,
            advance_days=30,
        )
        db.add(inst)
        db.commit()
        return u.id, inst.id, now


def create_reservation_naive_for_control_group(db, user_id: int, inst_id: int, start, end, barrier: Barrier):
    """对照组：故意不加排他写锁与乐观锁版本校验，直接查重后插入，用于复现竞态超订。"""
    overlap = db.execute(
        select(Reservation.id).where(
            and_(
                Reservation.instrument_id == inst_id,
                Reservation.status.in_(ACTIVE_RESERVATION_STATUSES),
                Reservation.start_time < end,
                Reservation.end_time > start,
            )
        )
    ).scalar_one_or_none()
    # 同步窗口放大真实高并发读-检-写竞态
    barrier.wait(timeout=10)
    if overlap is not None:
        return 409
    db.add(
        Reservation(
            user_id=user_id,
            instrument_id=inst_id,
            start_time=start,
            end_time=end,
            purpose="无锁对照实验",
            status=ReservationStatus.APPROVED.value,
        )
    )
    try:
        db.commit()
        return 201
    except Exception:
        db.rollback()
        return 500


def run_overbooking_experiment() -> list[dict]:
    """实验 A：10/20/50/100 并发度下无锁对照组 vs 本平台事务+乐观锁方案超订率对比（各 5 轮）。"""
    levels = [10, 20, 50, 100]
    rounds = 5
    results = []

    with tempfile.TemporaryDirectory() as td:
        td_path = Path(td)
        for c in levels:
            naive_overbooks = 0
            naive_total_success = 0
            locked_overbooks = 0
            locked_total_success = 0
            locked_latencies: list[float] = []

            for r in range(rounds):
                # 1. 无锁对照组
                eng_n = _make_isolated_engine(td_path / f"naive_{c}_{r}.db")
                SessN = sessionmaker(bind=eng_n, autoflush=False, autocommit=False)
                uid, iid, now = _seed_bench_db(SessN)
                slot_s = now + timedelta(hours=10 + r * 3)
                slot_e = slot_s + timedelta(hours=2)
                bar_n = Barrier(c)

                def _naive_task(_idx, sess=SessN, u=uid, i_id=iid, s=slot_s, e=slot_e, bar=bar_n):
                    db = sess()
                    try:
                        return create_reservation_naive_for_control_group(db, u, i_id, s, e, bar)
                    finally:
                        db.close()

                with ThreadPoolExecutor(max_workers=c) as ex:
                    list(as_completed([ex.submit(_naive_task, i) for i in range(c)]))
                with SessN() as vdb:
                    cnt = vdb.execute(select(func.count(Reservation.id))).scalar() or 0
                naive_total_success += cnt
                if cnt > 1:
                    naive_overbooks += 1
                eng_n.dispose()

                # 2. 本平台排他写事务 + 乐观锁方案
                eng_l = _make_isolated_engine(td_path / f"locked_{c}_{r}.db")
                SessL = sessionmaker(bind=eng_l, autoflush=False, autocommit=False, expire_on_commit=False)
                uid_l, iid_l, now_l = _seed_bench_db(SessL)
                slot_sl = now_l + timedelta(hours=10 + r * 3)
                slot_el = slot_sl + timedelta(hours=2)
                bar_l = Barrier(c)

                def _locked_task(_idx, sess=SessL, u=uid_l, i_id=iid_l, s=slot_sl, e=slot_el, bar=bar_l):
                    db = sess()
                    try:
                        user = db.get(User, u)
                        bar.wait(timeout=15)
                        t0 = time.perf_counter()
                        try:
                            create_reservation(db, user, i_id, s, e, purpose="防超订实验")
                            code = 201
                        except Exception as exc:
                            code = getattr(exc, "status_code", 500)
                        ms = (time.perf_counter() - t0) * 1000.0
                        return code, ms
                    finally:
                        db.close()

                with ThreadPoolExecutor(max_workers=c) as ex:
                    outs = [f.result() for f in as_completed([ex.submit(_locked_task, i) for i in range(c)])]
                for _code, ms in outs:
                    locked_latencies.append(ms)
                with SessL() as vdb:
                    cnt_l = vdb.execute(select(func.count(Reservation.id))).scalar() or 0
                locked_total_success += cnt_l
                if cnt_l > 1:
                    locked_overbooks += 1
                eng_l.dispose()

            results.append(
                {
                    "concurrency": c,
                    "rounds": rounds,
                    "naive_avg_inserted": round(naive_total_success / rounds, 2),
                    "naive_overbook_rounds": naive_overbooks,
                    "naive_overbook_rate_pct": round(naive_overbooks * 100.0 / rounds, 1),
                    "locked_avg_inserted": round(locked_total_success / rounds, 2),
                    "locked_overbook_rounds": locked_overbooks,
                    "locked_overbook_rate_pct": round(locked_overbooks * 100.0 / rounds, 1),
                    "locked_p50_ms": _percentile(locked_latencies, 50),
                    "locked_p95_ms": _percentile(locked_latencies, 95),
                    "locked_p99_ms": _percentile(locked_latencies, 99),
                }
            )
            print(f"[实验A] 并发={c}: 无锁超订率={results[-1]['naive_overbook_rate_pct']}% (均成功{results[-1]['naive_avg_inserted']}条) | 本平台超订率={results[-1]['locked_overbook_rate_pct']}% (均成功{results[-1]['locked_avg_inserted']}条)")
    return results


def run_api_latency_benchmark() -> list[dict]:
    """实验 B：10/20/50/100 并发下核心 API（仪器查询、安全资质查询、无冲突预约）延迟与吞吐量实测。"""
    levels = [10, 20, 50, 100]
    bench_rows = []

    with tempfile.TemporaryDirectory() as td:
        eng = _make_isolated_engine(Path(td) / "api_bench.db")
        Sess = sessionmaker(bind=eng, autoflush=False, autocommit=False, expire_on_commit=False)
        uid, iid, now = _seed_bench_db(Sess)
        token, _ = create_token(str(uid), UserRole.STUDENT.value, token_type="access")
        headers = {"Authorization": f"Bearer {token}"}

        app = create_app()

        def _override_db():
            db = Sess()
            try:
                yield db
            finally:
                db.close()

        app.dependency_overrides[get_db] = _override_db

        with TestClient(app) as client:
            for c in levels:
                # 1. 仪器目录查询（读接口）
                def _read_inst(_):
                    t0 = time.perf_counter()
                    r = client.get("/api/v1/instruments", headers=headers)
                    return r.status_code, (time.perf_counter() - t0) * 1000.0

                t_all0 = time.perf_counter()
                with ThreadPoolExecutor(max_workers=c) as ex:
                    outs = [f.result() for f in as_completed([ex.submit(_read_inst, i) for i in range(c)])]
                wall = max(time.perf_counter() - t_all0, 1e-6)
                lats = [m for _, m in outs]
                ok = sum(1 for s, _ in outs if s == 200)
                bench_rows.append(
                    {
                        "endpoint": "GET /api/v1/instruments",
                        "concurrency": c,
                        "requests": c,
                        "success_rate_pct": round(ok * 100.0 / c, 1),
                        "p50_ms": _percentile(lats, 50),
                        "p95_ms": _percentile(lats, 95),
                        "p99_ms": _percentile(lats, 99),
                        "qps": round(c / wall, 1),
                    }
                )

                # 2. 安全资质实时校验（读+逻辑）
                def _read_qual(_):
                    t0 = time.perf_counter()
                    r = client.get("/api/v1/safety/qualifications/me", headers=headers)
                    return r.status_code, (time.perf_counter() - t0) * 1000.0

                t_all0 = time.perf_counter()
                with ThreadPoolExecutor(max_workers=c) as ex:
                    outs = [f.result() for f in as_completed([ex.submit(_read_qual, i) for i in range(c)])]
                wall = max(time.perf_counter() - t_all0, 1e-6)
                lats = [m for _, m in outs]
                ok = sum(1 for s, _ in outs if s == 200)
                bench_rows.append(
                    {
                        "endpoint": "GET /api/v1/safety/qualifications/me",
                        "concurrency": c,
                        "requests": c,
                        "success_rate_pct": round(ok * 100.0 / c, 1),
                        "p50_ms": _percentile(lats, 50),
                        "p95_ms": _percentile(lats, 95),
                        "p99_ms": _percentile(lats, 99),
                        "qps": round(c / wall, 1),
                    }
                )

                def _create_res(idx: int, cur_c=c):
                    # 严格保证互不重叠且位于 advance_days=30 天窗口内（最大 100*200+99 = 20099 分钟 ≈ 14 天）
                    s = now + timedelta(minutes=120 + (cur_c * 200) + idx * 2)
                    e = s + timedelta(minutes=1)
                    t0 = time.perf_counter()
                    r = client.post(
                        "/api/v1/reservations",
                        json={"instrument_id": iid, "start_time": s.isoformat(), "end_time": e.isoformat(), "purpose": f"压测 #{idx}"},
                        headers=headers,
                    )
                    return r.status_code, (time.perf_counter() - t0) * 1000.0

                t_all0 = time.perf_counter()
                with ThreadPoolExecutor(max_workers=c) as ex:
                    outs = [f.result() for f in as_completed([ex.submit(_create_res, i) for i in range(c)])]
                wall = max(time.perf_counter() - t_all0, 1e-6)
                lats = [m for _, m in outs]
                ok = sum(1 for s, _ in outs if s == 201)
                bench_rows.append(
                    {
                        "endpoint": "POST /api/v1/reservations",
                        "concurrency": c,
                        "requests": c,
                        "success_rate_pct": round(ok * 100.0 / c, 1),
                        "p50_ms": _percentile(lats, 50),
                        "p95_ms": _percentile(lats, 95),
                        "p99_ms": _percentile(lats, 99),
                        "qps": round(c / wall, 1),
                    }
                )
        eng.dispose()
    return bench_rows


def main():
    docs_dir = ROOT / "docs"
    docs_dir.mkdir(parents=True, exist_ok=True)
    print("开始执行实验 A：并发防超订正确性对比...")
    exp_a = run_overbooking_experiment()
    print("开始执行实验 B：核心接口吞吐与延迟基准...")
    exp_b = run_api_latency_benchmark()

    payload = {
        "generated_at": datetime.now(UTC).isoformat(),
        "environment": {
            "python": sys.version.split()[0],
            "database": "SQLite 3 (WAL mode, BEGIN IMMEDIATE + Optimistic CAS)",
        },
        "overbooking_comparison": exp_a,
        "api_latency_benchmark": exp_b,
    }
    json_path = docs_dir / "bench_results.json"
    json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    csv_path = docs_dir / "bench_results.csv"
    with csv_path.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=[
                "endpoint", "concurrency", "requests", "success_rate_pct", "p50_ms", "p95_ms", "p99_ms", "qps"
            ],
        )
        writer.writeheader()
        writer.writerows(exp_b)
    print(f"压测结果已写入：{json_path} 与 {csv_path}")


if __name__ == "__main__":
    main()
