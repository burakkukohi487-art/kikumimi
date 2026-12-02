"""管理者の登録、ログイン、ログアウト(FR-001〜006)。"""

from datetime import timedelta

from fastapi import APIRouter, Response
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import clock, errors
from app.config import get_settings
from app.deps import ADMIN_COOKIE, CurrentAdmin, CurrentAdminSession, Db, NoDeviceInUse
from app.errors import ApiError
from app.models import Admin, AdminSession
from app.schemas import AdminOut, LoginRequest, RegisterRequest
from app.security import (
    dummy_verify,
    hash_password,
    hash_token,
    new_token,
    verify_password,
)

router = APIRouter(prefix="/api/auth", tags=["auth"])

# ブラウザを閉じても7日間ログインを保つ(FR-006)
SESSION_TTL = timedelta(days=7)


def _admin_out(admin: Admin) -> AdminOut:
    """管理者を、応答に返す形にする。パスワードのハッシュは含めない。

    Args:
        admin: 管理者。

    Returns:
        画面に返す管理者の情報。
    """
    return AdminOut(id=admin.id, name=admin.name, email=admin.email)


def _start_session(db: Session, admin: Admin, response: Response) -> None:
    """ログイン状態を作り、Cookie を発行する。

    サーバー側にはトークンのハッシュだけを残し、ログアウトで直ちに無効にできるようにする(FR-006)。

    Args:
        db: DB の Session。
        admin: ログインする管理者。
        response: Cookie を付ける応答。
    """
    token = new_token()
    db.add(
        AdminSession(
            admin_id=admin.id,
            token_hash=hash_token(token),
            expires_at=clock.utcnow() + SESSION_TTL,
        )
    )
    db.commit()
    response.set_cookie(
        ADMIN_COOKIE,
        token,
        max_age=int(SESSION_TTL.total_seconds()),
        path="/",
        # スクリプトから読めないようにし、他サイトからの送信には付けない(R2、R13)
        httponly=True,
        samesite="lax",
        secure=get_settings().cookie_secure,
    )


@router.post("/register", status_code=201, dependencies=[NoDeviceInUse])
def register(body: RegisterRequest, db: Db, response: Response) -> AdminOut:
    """アカウントを登録し、そのままログイン状態にする。"""
    if db.scalar(select(Admin.id).where(Admin.email == body.email)) is not None:
        raise ApiError(409, errors.EMAIL_TAKEN)
    admin = Admin(name=body.name, email=body.email, password_hash=hash_password(body.password))
    db.add(admin)
    try:
        db.flush()
    except IntegrityError:
        # 同じメールアドレスで同時に登録された場合も、先の確認と同じ応答にする
        db.rollback()
        raise ApiError(409, errors.EMAIL_TAKEN) from None
    _start_session(db, admin, response)
    return _admin_out(admin)


@router.post("/login", dependencies=[NoDeviceInUse])
def login(body: LoginRequest, db: Db, response: Response) -> AdminOut:
    """ログインする。

    失敗の理由(未登録か、パスワードの誤りか)は応答でも時間でも区別させない(FR-005、R3)。
    """
    admin = db.scalar(select(Admin).where(Admin.email == body.email.strip().lower()))
    if admin is None:
        dummy_verify(body.password)
        raise ApiError(401, errors.INVALID_CREDENTIALS)
    if not verify_password(admin.password_hash, body.password):
        raise ApiError(401, errors.INVALID_CREDENTIALS)
    _start_session(db, admin, response)
    return _admin_out(admin)


@router.post("/logout", status_code=204)
def logout(session: CurrentAdminSession, db: Db, response: Response) -> None:
    """ログアウトする。サーバー側の記録を消し、Cookie が残っていても直ちに無効にする。"""
    db.delete(session)
    db.commit()
    response.delete_cookie(
        ADMIN_COOKIE,
        path="/",
        httponly=True,
        samesite="lax",
        secure=get_settings().cookie_secure,
    )


@router.get("/me")
def me(admin: CurrentAdmin) -> AdminOut:
    """ログイン中の管理者を返す。"""
    return _admin_out(admin)
