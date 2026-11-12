"""グループの入口とコード。

入口はグループと種別ごとに1行で、再発行では行を上書きする(R6)。状態は次のとおり。

| 状態 | 条件 |
|---|---|
| not_issued | `code` が NULL、`disabled_reason` が NULL |
| active | `code` あり、期限なしまたは期限内 |
| expired | `code` あり、`expires_at` を過ぎた |
| disabled | `code` が NULL、`disabled_reason` あり |
"""

from datetime import datetime

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import clock
from app.config import get_settings
from app.models import EntryKind, GroupEntry
from app.schemas import AdminEntryOut, EntryStatus, ResidentEntryOut
from app.security import new_code, new_entry_token

# 36の6乗(約22億)通りなので重複はほぼ起きないが、起きても作り直せるよう余裕を持たせる
_CODE_RETRIES = 10


def assign_new_code(db: Session, entry: GroupEntry) -> None:
    """入口に新しいコードを設定する。

    他のグループのコードと重なったら(`code` の UNIQUE 違反)作り直す(FR-010)。
    savepoint の中で確かめるので、外側のトランザクションと行ロックはそのまま保たれる。

    Args:
        db: DB の Session。
        entry: DB に保存済みの入口。

    Raises:
        RuntimeError: 作り直しても重複が続いた場合。
    """
    for _ in range(_CODE_RETRIES):
        try:
            with db.begin_nested():
                entry.code = new_code()
                db.flush()
            return
        except IntegrityError:
            continue
    raise RuntimeError("招待コードを生成できませんでした")


def create_entries(db: Session, group_id: str) -> None:
    """グループ作成時に入口を2つ作る。

    利用者用はすぐに使えるようコードを作り(FR-014)、管理者用は必要なときに
    オーナーが発行するのでコードを作らない(FR-011)。

    Args:
        db: DB の Session。
        group_id: 作成したグループの ID。
    """
    now = clock.utcnow()
    resident = GroupEntry(group_id=group_id, kind="resident", entry_token=new_entry_token())
    admin = GroupEntry(group_id=group_id, kind="admin", entry_token=new_entry_token())
    db.add_all([resident, admin])
    db.flush()
    assign_new_code(db, resident)
    resident.code_issued_at = now


def get_entries(db: Session, group_id: str) -> dict[EntryKind, GroupEntry]:
    """グループの入口を種別ごとに返す。

    Args:
        db: DB の Session。
        group_id: グループの ID。

    Returns:
        種別をキーにした入口。
    """
    rows = db.scalars(select(GroupEntry).where(GroupEntry.group_id == group_id))
    return {row.kind: row for row in rows}


def entry_status(entry: GroupEntry, now: datetime | None = None) -> EntryStatus:
    """入口の状態を判定する。

    Args:
        entry: 入口。
        now: 判定に使う現在時刻。省略すると `clock.utcnow()`。

    Returns:
        入口の状態。
    """
    if entry.code is None:
        return "disabled" if entry.disabled_reason is not None else "not_issued"
    if entry.expires_at is not None and entry.expires_at <= (now or clock.utcnow()):
        return "expired"
    return "active"


def entry_url(entry: GroupEntry) -> str:
    """入口の URL を作る。

    QR を別の端末で読み取って開けるよう、`APP_BASE_URL` を基準にする(R11)。

    Args:
        entry: 入口。

    Returns:
        入口の URL。
    """
    base = get_settings().app_base_url
    prefix = "/e/" if entry.kind == "resident" else "/admin/e/"
    return f"{base}{prefix}{entry.entry_token}"


def resident_entry_view(entry: GroupEntry) -> ResidentEntryOut:
    """利用者用の入口を、管理画面に返す形にする。

    Args:
        entry: 利用者用の入口。

    Returns:
        画面に返す値。
    """
    return ResidentEntryOut(
        url=entry_url(entry),
        code=entry.code,
        status=entry_status(entry),
        disabled_reason=entry.disabled_reason,
    )


def admin_entry_view(entry: GroupEntry) -> AdminEntryOut:
    """管理者用の入口を、管理画面に返す形にする。

    Args:
        entry: 管理者用の入口。

    Returns:
        画面に返す値。
    """
    return AdminEntryOut(
        url=entry_url(entry),
        code=entry.code,
        status=entry_status(entry),
        expires_at=entry.expires_at,
        disabled_reason=entry.disabled_reason,
    )
