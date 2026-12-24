"""SQLAlchemy 2.0 数据库引擎、会话工厂与并发写事务控制。"""

from __future__ import annotations

import random
import time
from collections.abc import Generator
from contextlib import contextmanager

from sqlalchemy import create_engine, event, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from sqlalchemy.pool import NullPool

from backend.app.core.config import get_settings


class Base(DeclarativeBase):
    """ORM 模型基类。"""


def build_engine(database_url: str | None = None):
    """根据连接串构造数据库引擎，SQLite 自动开启 WAL 与外键约束。"""
    url = database_url or get_settings().database_url
    is_sqlite = url.startswith("sqlite")
    connect_args = {"check_same_thread": False, "timeout": 30} if is_sqlite else {}
    engine_kwargs = {"connect_args": connect_args, "future": True, "pool_pre_ping": not is_sqlite}
    if is_sqlite:
        # SQLite 本地/高并发压测使用 NullPool，避免默认 QueuePool(5+10) 在 >15 并发时触发连接池超时
        engine_kwargs["poolclass"] = NullPool
    engine = create_engine(url, **engine_kwargs)

    if is_sqlite:

        @event.listens_for(engine, "connect")
        def _set_sqlite_pragma(dbapi_connection, _connection_record):
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA journal_mode=WAL;")
            cursor.execute("PRAGMA foreign_keys=ON;")
            cursor.execute("PRAGMA busy_timeout=10000;")
            cursor.execute("PRAGMA synchronous=NORMAL;")
            cursor.close()

    return engine


settings = get_settings()
engine = build_engine(settings.database_url)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)


def get_db() -> Generator[Session, None, None]:
    """FastAPI 请求级数据库会话依赖。"""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


@contextmanager
def begin_write_transaction(db: Session) -> Generator[Session, None, None]:
    """跨方言排他写事务封装：SQLite 使用 BEGIN IMMEDIATE 防止写锁升级死锁。"""
    dialect = db.bind.dialect.name if db.bind is not None else "sqlite"
    if dialect == "sqlite":
        # 若当前会话尚有隐式事务，先安全结束，再显式开启 IMMEDIATE 写事务；遇锁忙执行有界随机退避重试
        if db.in_transaction():
            db.commit()
        max_attempts = 12
        for attempt in range(max_attempts):
            try:
                db.execute(text("BEGIN IMMEDIATE"))
                break
            except OperationalError as exc:
                db.rollback()
                msg = str(exc).lower()
                if ("locked" in msg or "busy" in msg) and attempt < max_attempts - 1:
                    time.sleep(random.uniform(0.015, 0.065) * (1 + attempt * 0.25))
                    continue
                raise
        try:
            yield db
            db.commit()
        except Exception:
            db.rollback()
            raise
    else:
        try:
            yield db
            db.commit()
        except Exception:
            db.rollback()
            raise
