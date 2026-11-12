"""権限の判定。

権限の判定はすべてここに集め、各 API は依存として使う。画面の表示の分岐には頼らない(FR-033)。
"""

from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import clock, errors
from app.db import get_db
from app.errors import ApiError
from app.models import Admin, AdminSession, Device, Membership
from app.security import hash_token

ADMIN_COOKIE = "kikumimi_admin"
DEVICE_COOKIE = "kikumimi_device"

Db = Annotated[Session, Depends(get_db)]


def find_admin_session(request: Request, db: Session) -> AdminSession | None:
    """Cookie から有効なログイン状態を探す。

    Args:
        request: リクエスト。
        db: DB の Session。

    Returns:
        有効なログイン状態。Cookie がない、一致しない、または期限切れなら None。
    """
    token = request.cookies.get(ADMIN_COOKIE)
    if not token:
        return None
    session = db.scalar(select(AdminSession).where(AdminSession.token_hash == hash_token(token)))
    if session is None or session.expires_at <= clock.utcnow():
        return None
    return session


def current_admin_session(request: Request, db: Db) -> AdminSession:
    """有効なログイン状態を返す。

    期限切れも未ログインと同じ 401 にする。画面はどちらでもログイン画面へ案内するためである。

    Raises:
        ApiError: 401 `not_authenticated`。
    """
    session = find_admin_session(request, db)
    if session is None:
        raise ApiError(401, errors.NOT_AUTHENTICATED)
    return session


CurrentAdminSession = Annotated[AdminSession, Depends(current_admin_session)]


def current_admin(session: CurrentAdminSession) -> Admin:
    """ログイン中の管理者を返す。

    Raises:
        ApiError: 401 `not_authenticated`。
    """
    return session.admin


CurrentAdmin = Annotated[Admin, Depends(current_admin)]


def membership(group_id: str, admin: CurrentAdmin, db: Db) -> Membership:
    """パスのグループへの所属を返す。

    所属していないグループは、存在するかどうかにかかわらず 404 にする。403 と 404 を
    使い分けると、他のグループの存在が分かってしまうためである(FR-031、R8)。

    Raises:
        ApiError: 404 `not_found`。
    """
    found = db.get(Membership, {"group_id": group_id, "admin_id": admin.id})
    if found is None:
        raise ApiError(404, errors.NOT_FOUND)
    return found


CurrentMembership = Annotated[Membership, Depends(membership)]


def owner_membership(member: CurrentMembership) -> Membership:
    """パスのグループのオーナーとしての所属を返す。

    所属は確認済みなので、ここでは存在を隠す必要がなく 403 を返す。

    Raises:
        ApiError: 403 `owner_required`。
    """
    if member.role != "owner":
        raise ApiError(403, errors.OWNER_REQUIRED)
    return member


OwnerMembership = Annotated[Membership, Depends(owner_membership)]


def find_device(request: Request, db: Session) -> Device | None:
    """Cookie から有効な端末を探す。

    有効期間を過ぎた端末は、ないものとして扱う(FR-019)。

    Args:
        request: リクエスト。
        db: DB の Session。

    Returns:
        有効な端末。Cookie がない、一致しない、または期限切れなら None。
    """
    token = request.cookies.get(DEVICE_COOKIE)
    if not token:
        return None
    device = db.scalar(select(Device).where(Device.token_hash == hash_token(token)))
    if device is None or is_device_expired(device):
        return None
    return device


def is_device_expired(device: Device) -> bool:
    """端末が有効期間を過ぎたか判定する。

    Args:
        device: 端末。

    Returns:
        有効期間を設定していて、それを過ぎていれば True。
    """
    return device.expires_at is not None and device.expires_at <= clock.utcnow()


def current_device(request: Request, db: Db) -> Device:
    """Cookie の端末を返す。

    Raises:
        ApiError: 401 `device_not_found`。
    """
    device = find_device(request, db)
    if device is None:
        raise ApiError(401, errors.DEVICE_NOT_FOUND)
    return device


CurrentDevice = Annotated[Device, Depends(current_device)]
