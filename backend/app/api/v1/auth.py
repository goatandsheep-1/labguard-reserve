"""身份认证、令牌刷新与用户管理 API 路由。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.core.audit import record_audit
from backend.app.core.config import get_settings
from backend.app.core.database import get_db
from backend.app.core.security import (
    UserRole,
    create_token,
    decode_token,
    get_current_user,
    hash_password,
    mask_phone,
    require_roles,
    verify_password,
)
from backend.app.models.entities import User
from backend.app.schemas.dto import (
    LoginRequest,
    RefreshRequest,
    RegisterRequest,
    TokenResponse,
    UserOut,
    UserRoleUpdateRequest,
)
from backend.app.services.safety_service import get_highest_valid_safety_level

router = APIRouter(prefix="/auth", tags=["认证与用户"])


def _serialize_user(db: Session, user: User) -> UserOut:
    highest = get_highest_valid_safety_level(db, user.id)
    return UserOut(
        id=user.id,
        student_or_staff_no=user.student_or_staff_no,
        username=user.username,
        full_name=user.full_name,
        role=user.role,
        lab_group=user.lab_group,
        phone_masked=user.phone_masked,
        credit_score=user.credit_score,
        is_active=user.is_active,
        highest_safety_level=highest,
        created_at=user.created_at,
    )


@router.post("/register", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def register(payload: RegisterRequest, request: Request, db: Session = Depends(get_db)):
    exists = db.execute(
        select(User).where(
            (User.username == payload.username) | (User.student_or_staff_no == payload.student_or_staff_no)
        )
    ).scalar_one_or_none()
    if exists is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={"code": "USER_EXISTS", "message": "用户名或学工号已被注册"},
        )
    user = User(
        student_or_staff_no=payload.student_or_staff_no.strip(),
        username=payload.username.strip(),
        full_name=payload.full_name.strip(),
        password_hash=hash_password(payload.password),
        role=UserRole.STUDENT.value,
        lab_group=payload.lab_group.strip(),
        phone_masked=mask_phone(payload.phone),
        credit_score=100,
    )
    db.add(user)
    db.flush()
    record_audit(
        db,
        actor_id=user.id,
        actor_name=user.full_name,
        action="USER_REGISTERED",
        target_type="user",
        target_id=user.id,
        after_summary=f"username={user.username},role={user.role}",
        ip_address=request.client.host if request.client else "127.0.0.1",
    )
    db.commit()
    db.refresh(user)
    return _serialize_user(db, user)


@router.post("/login", response_model=TokenResponse)
def login(payload: LoginRequest, request: Request, db: Session = Depends(get_db)):
    settings = get_settings()
    user = db.execute(select(User).where(User.username == payload.username.strip())).scalar_one_or_none()
    if user is None or not verify_password(payload.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "INVALID_CREDENTIALS", "message": "用户名或密码错误"},
        )
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={"code": "USER_DISABLED", "message": "该账号已被禁用"},
        )
    access_token, _ = create_token(str(user.id), user.role, token_type="access")
    refresh_token, _ = create_token(str(user.id), user.role, token_type="refresh")
    record_audit(
        db,
        actor_id=user.id,
        actor_name=user.full_name,
        action="USER_LOGIN",
        target_type="user",
        target_id=user.id,
        after_summary=f"role={user.role}",
        ip_address=request.client.host if request.client else "127.0.0.1",
    )
    db.commit()
    return TokenResponse(
        access_token=access_token,
        refresh_token=refresh_token,
        expires_in=settings.access_token_expire_minutes * 60,
        user=_serialize_user(db, user),
    )


@router.post("/refresh", response_model=TokenResponse)
def refresh_token(payload: RefreshRequest, db: Session = Depends(get_db)):
    settings = get_settings()
    decoded = decode_token(payload.refresh_token, expected_type="refresh")
    user_id = int(decoded["sub"])
    user = db.get(User, user_id)
    if user is None or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "USER_DISABLED", "message": "账号不存在或已被禁用"},
        )
    access_token, _ = create_token(str(user.id), user.role, token_type="access")
    new_refresh, _ = create_token(str(user.id), user.role, token_type="refresh")
    return TokenResponse(
        access_token=access_token,
        refresh_token=new_refresh,
        expires_in=settings.access_token_expire_minutes * 60,
        user=_serialize_user(db, user),
    )


@router.get("/me", response_model=UserOut)
def get_me(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return _serialize_user(db, current_user)


@router.get("/users", response_model=list[UserOut])
def list_users(
    _admin: User = Depends(require_roles(UserRole.LAB_ADMIN, UserRole.SYS_ADMIN)),
    db: Session = Depends(get_db),
):
    rows = db.execute(select(User).order_by(User.id.asc())).scalars().all()
    return [_serialize_user(db, u) for u in rows]


@router.patch("/users/{user_id}", response_model=UserOut)
def update_user_role(
    user_id: int,
    payload: UserRoleUpdateRequest,
    request: Request,
    admin: User = Depends(require_roles(UserRole.SYS_ADMIN)),
    db: Session = Depends(get_db),
):
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail={"code": "USER_NOT_FOUND", "message": "用户不存在"})
    before = f"role={user.role},active={user.is_active},credit={user.credit_score}"
    user.role = payload.role
    if payload.is_active is not None:
        user.is_active = payload.is_active
    if payload.credit_score is not None:
        user.credit_score = payload.credit_score
    record_audit(
        db,
        actor_id=admin.id,
        actor_name=admin.full_name,
        action="USER_UPDATED",
        target_type="user",
        target_id=user.id,
        before_summary=before,
        after_summary=f"role={user.role},active={user.is_active},credit={user.credit_score}",
        ip_address=request.client.host if request.client else "127.0.0.1",
    )
    db.commit()
    db.refresh(user)
    return _serialize_user(db, user)
