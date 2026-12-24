"""FastAPI 应用主入口与中间件装配。"""

from __future__ import annotations

import logging
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from backend.app.api.v1 import audit, auth, instruments, reservations, safety, stats, tickets
from backend.app.core.config import get_settings
from backend.app.core.database import Base, engine

logger = logging.getLogger("labguard")
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")


@asynccontextmanager
async def _lifespan(_app: FastAPI):
    # 开发模式确保表结构就绪；生产环境推荐使用 alembic upgrade head
    Base.metadata.create_all(bind=engine)
    yield


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        description="新疆大学智能科学与技术学院软件工程课程设计：支持高并发防超订预约、安全准入测评、多级审批 FSM 与防篡改审计链。",
        openapi_url=f"{settings.api_v1_prefix}/openapi.json",
        docs_url="/docs",
        lifespan=_lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def add_timing_header(request: Request, call_next):
        start = time.perf_counter()
        response = await call_next(request)
        elapsed_ms = (time.perf_counter() - start) * 1000.0
        response.headers["X-Process-Time-Ms"] = f"{elapsed_ms:.2f}"
        return response

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(_request: Request, exc: Exception):
        logger.exception("Unhandled error: %s", exc)
        return JSONResponse(
            status_code=500,
            content={"detail": {"code": "INTERNAL_ERROR", "message": "服务器内部错误，请查看系统日志"}},
        )

    prefix = settings.api_v1_prefix
    app.include_router(auth.router, prefix=prefix)
    app.include_router(instruments.router, prefix=prefix)
    app.include_router(safety.router, prefix=prefix)
    app.include_router(reservations.router, prefix=prefix)
    app.include_router(tickets.router, prefix=prefix)
    app.include_router(audit.router, prefix=prefix)
    app.include_router(stats.router, prefix=prefix)

    @app.get(f"{prefix}/health", tags=["健康检查"])
    def health_check():
        return {"status": "ok", "service": "labguard-reserve", "version": settings.app_version}

    return app


app = create_app()
