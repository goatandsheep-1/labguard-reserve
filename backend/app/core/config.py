"""LabGuard Reserve 核心配置管理。"""

from __future__ import annotations

import secrets
from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """应用运行参数，支持环境变量覆盖。"""

    model_config = SettingsConfigDict(env_prefix="LABGUARD_", env_file=".env", extra="ignore")

    app_name: str = "高校实验室仪器预约与安全准入平台 (LabGuard Reserve)"
    app_version: str = "1.0.0"
    api_v1_prefix: str = "/api/v1"
    debug: bool = False

    database_url: str = "sqlite:///./labguard.db"

    # 若未通过环境变量注入，进程启动时生成高熵随机密钥；生产环境请显式配置 LABGUARD_JWT_SECRET_KEY
    jwt_secret_key: str = Field(default_factory=lambda: secrets.token_urlsafe(32))
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 30
    refresh_token_expire_days: int = 7

    # 业务规则参数（对应 CR-01 / CR-02 / CR-03）
    no_show_grace_minutes: int = 15
    no_show_credit_penalty: int = 10
    min_credit_for_hazardous: int = 60
    safety_pass_score: int = 80
    safety_valid_days: int = 180

    cors_origins: list[str] = [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:4173",
        "http://127.0.0.1:4173",
    ]


@lru_cache
def get_settings() -> Settings:
    return Settings()
