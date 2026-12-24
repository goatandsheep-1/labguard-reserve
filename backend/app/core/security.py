"""密码哈希、JWT 双令牌认证与 RBAC 细粒度权限控制。"""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from enum import StrEnum

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from backend.app.core.config import get_settings
from backend.app.core.database import get_db

bearer_scheme = HTTPBearer(auto_error=False)


class UserRole(StrEnum):
    STUDENT = "student"
    MENTOR = "mentor"
    LAB_ADMIN = "lab_admin"
    SYS_ADMIN = "sys_admin"


def hash_password(password: str, *, iterations: int = 120_000) -> str:
    """使用标准库 PBKDF2-HMAC-SHA256 + 随机盐生成密码摘要。"""
    salt = secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    return f"pbkdf2_sha256${iterations}${base64.b64encode(salt).decode()}${base64.b64encode(dk).decode()}"


def verify_password(password: str, stored_hash: str) -> bool:
    """恒定时间校验密码，避免时序侧信道。"""
    try:
        scheme, iter_str, salt_b64, dk_b64 = stored_hash.split("$", 3)
        if scheme != "pbkdf2_sha256":
            return False
        iterations = int(iter_str)
        salt = base64.b64decode(salt_b64.encode())
        expected = base64.b64decode(dk_b64.encode())
    except (ValueError, TypeError):
        return False
    actual = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    return hmac.compare_digest(actual, expected)


def create_token(subject: str, role: str, token_type: str = "access") -> tuple[str, datetime]:
    """签发 JWT Access 或 Refresh Token。"""
    settings = get_settings()
    now = datetime.now(UTC)
    if token_type == "refresh":
        expires_at = now + timedelta(days=settings.refresh_token_expire_days)
    else:
        expires_at = now + timedelta(minutes=settings.access_token_expire_minutes)
    payload = {
        "sub": subject,
        "role": role,
        "typ": token_type,
        "iat": int(now.timestamp()),
        "exp": int(expires_at.timestamp()),
        "jti": secrets.token_hex(8),
    }
    encoded = jwt.encode(payload, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)
    return encoded, expires_at


def decode_token(token: str, expected_type: str = "access") -> dict:
    """校验 JWT 签名、过期时间与令牌类型。"""
    settings = get_settings()
    try:
        payload = jwt.decode(
            token,
            settings.jwt_secret_key,
            algorithms=[settings.jwt_algorithm],
        )
    except jwt.ExpiredSignatureError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "TOKEN_EXPIRED", "message": "登录令牌已过期，请刷新或重新登录"},
        ) from exc
    except jwt.InvalidTokenError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "TOKEN_INVALID", "message": "无效的身份令牌"},
        ) from exc

    if payload.get("typ") != expected_type:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "TOKEN_TYPE_MISMATCH", "message": "令牌类型不匹配"},
        )
    return payload


def mask_phone(phone: str | None) -> str:
    """手机号脱敏显示（如 138****5678）。"""
    if not phone:
        return ""
    cleaned = phone.strip()
    if len(cleaned) >= 7:
        return f"{cleaned[:3]}****{cleaned[-4:]}"
    return "****"


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
):
    """提取并校验当前登录用户实体。"""
    from backend.app.models.entities import User

    if credentials is None or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "AUTH_REQUIRED", "message": "请先登录获取访问令牌"},
        )
    payload = decode_token(credentials.credentials, expected_type="access")
    user_id = payload.get("sub")
    if not user_id or not str(user_id).isdigit():
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "TOKEN_INVALID", "message": "令牌主体标识异常"},
        )
    user = db.get(User, int(user_id))
    if user is None or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "USER_DISABLED", "message": "账号不存在或已被禁用"},
        )
    return user


def require_roles(*allowed_roles: UserRole) -> Callable:
    """构造 RBAC 角色守卫依赖。"""
    allowed = {r.value for r in allowed_roles}

    def _checker(current_user=Depends(get_current_user)):
        if current_user.role not in allowed:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail={
                    "code": "PERMISSION_DENIED",
                    "message": f"当前角色 {current_user.role} 无权执行此操作",
                },
            )
        return current_user

    return _checker
