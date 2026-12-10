"""権限の判定。

権限の判定はすべてここに集め、各 API は依存として使う。画面の表示の分岐には頼らない(FR-033)。
"""

from datetime import timedelta
from typing import Annotated

from fastapi import Depends, Request, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import clock, errors
from app.config import get_settings
from app.db import get_db
from app.errors import ApiError
from app.models import Admin, AdminSession, Device, Membership, NameRequest, Resident
from app.security import hash_token

ADMIN_COOKIE = "kikumimi_admin"
DEVICE_COOKIE = "kikumimi_device"

# Chrome は Cookie の期限を最長400日に制限する。利用者画面を開くたびに延長する(R5)
DEVICE_COOKIE_MAX_AGE = int(timedelta(days=400).total_seconds())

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


def current_resident(device: CurrentDevice) -> Resident:
    """端末に結びついた利用者を返す(005 の権限「利用者」)。

    体調の記録と要望は、登録済みかつ有効期間内の端末からだけ受け付ける(005 FR-023)。
    有効期間切れは `current_device` が 401 にする。登録を解除された利用者の端末も同じ
    401 にするので、画面はどちらでも 001 の入口の案内へ移る。

    Raises:
        ApiError: 401 `device_not_found`。
    """
    if device.resident is None:
        raise ApiError(401, errors.DEVICE_NOT_FOUND)
    return device.resident


CurrentResident = Annotated[Resident, Depends(current_resident)]


def no_device_in_use(request: Request, db: Db) -> None:
    """利用者として利用中の端末では、管理者の登録とログインを拒否する(FR-044、R19)。

    利用中とは、利用者に結びついているか、同名の申請の確認待ちであることをいう。
    施設の端末を利用者に渡したまま職員がログインすると、利用者が管理画面を開けてしまう
    ためである。先に使っている利用者を優先し、終える操作(切り替えや取り下げ)は人が行う。
    メールアドレスやパスワードを確かめる前に呼ぶ。認証情報の正誤で応答を変えないため。

    Raises:
        ApiError: 409 `device_in_use`。
    """
    device = find_device(request, db)
    if device is None:
        return
    pending = db.scalar(
        select(NameRequest.id)
        .where(NameRequest.device_id == device.id, NameRequest.status == "pending")
        .limit(1)
    )
    if device.resident_id is not None or pending is not None:
        raise ApiError(409, errors.DEVICE_IN_USE)


NoDeviceInUse = Depends(no_device_in_use)


def no_admin_logged_in(request: Request, db: Db) -> None:
    """管理者としてログイン中のブラウザでは、利用者の利用開始を拒否する(FR-044、R19)。

    ログインしたまま利用者に渡すと、利用者が管理画面を開けてしまうためである。
    コードを照合する前に呼び、入力ミスに数えない。

    Raises:
        ApiError: 409 `admin_logged_in`。
    """
    if find_admin_session(request, db) is not None:
        raise ApiError(409, errors.ADMIN_LOGGED_IN)


NoAdminLoggedIn = Depends(no_admin_logged_in)


def set_device_cookie(response: Response, token: str, device: Device) -> None:
    """端末の Cookie を発行、または期限を延長する。

    端末に有効期間があるときは、Cookie の期限をその残りまでにする。期間そのものは
    サーバー側で判定するので(FR-019)、これはブラウザに不要な Cookie を残さないためである。

    Args:
        response: Cookie を付ける応答。
        token: 端末のトークン。
        device: 端末。
    """
    max_age = DEVICE_COOKIE_MAX_AGE
    if device.expires_at is not None:
        remaining = int((device.expires_at - clock.utcnow()).total_seconds())
        max_age = max(0, min(max_age, remaining))
    response.set_cookie(
        DEVICE_COOKIE,
        token,
        max_age=max_age,
        path="/",
        # スクリプトから読めないようにし、他サイトからの送信には付けない(R4、R13)
        httponly=True,
        samesite="lax",
        secure=get_settings().cookie_secure,
    )
