"""グループの入口とコード。

入口はグループと種別ごとに1行で、再発行では行を上書きする(R6)。状態は次のとおり。

| 状態 | 条件 |
|---|---|
| not_issued | `code` が NULL、`disabled_reason` が NULL |
| active | `code` あり、期限なしまたは期限内 |
| expired | `code` あり、`expires_at` を過ぎた |
| disabled | `code` が NULL、`disabled_reason` あり |
"""

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Literal

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import clock, errors
from app.config import get_settings
from app.errors import ApiError
from app.models import Device, EntryKind, GroupEntry, NameRequest, Resident
from app.schemas import AdminEntryOut, EntryStatus, ResidentEntryOut
from app.security import hash_token, new_code, new_entry_token, new_token
from app.services.ownership import lock_and_require_owner

# 36の6乗(約22億)通りなので重複はほぼ起きないが、起きても作り直せるよう余裕を持たせる
_CODE_RETRIES = 10

# 連続でこの回数だけ誤ると、コードを無効にする(FR-035)
MAX_FAILED_ATTEMPTS = 5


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
    url = entry_url(entry)
    status = entry_status(entry)
    return ResidentEntryOut(
        url=url,
        # 展示では来場者にコードを入力させないよう、コードを URL に含めた入口も用意する
        # (FR-042、R17)。使えないコードを載せた URL を配らないよう、有効なときだけ作る
        prefilled_url=f"{url}?code={entry.code}" if status == "active" else None,
        code=entry.code,
        status=status,
        disabled_reason=entry.disabled_reason,
    )


def admin_entry_view(entry: GroupEntry) -> AdminEntryOut:
    """管理者用の入口を、管理画面に返す形にする。

    Args:
        entry: 管理者用の入口。

    Returns:
        画面に返す値。
    """
    status = entry_status(entry)
    if status == "expired":
        # 期限切れのコードは二度と使えないので、表示しても配り直しの誤りを招くだけである。
        # 発行する前と同じ表示に戻す(FR-048)。照合での期限切れの扱いは entry_status のまま
        return AdminEntryOut(
            url=entry_url(entry),
            code=None,
            status="not_issued",
            expires_at=None,
            disabled_reason=None,
        )
    return AdminEntryOut(
        url=entry_url(entry),
        code=entry.code,
        status=status,
        expires_at=entry.expires_at,
        disabled_reason=entry.disabled_reason,
    )


# 管理者用のコードは、発行からこの時間だけ使える(FR-011)
ADMIN_CODE_TTL = timedelta(minutes=30)


def _lock_group_entry(db: Session, group_id: str, kind: EntryKind) -> GroupEntry:
    """グループの入口の行をロックして返す。

    発行や無効化と、入口からの入力を直列にするため。

    Args:
        db: DB の Session。
        group_id: グループの ID。
        kind: 入口の種別。

    Returns:
        ロックした入口。トランザクションが終わるまでロックを保つ。
    """
    return db.scalars(
        select(GroupEntry)
        .where(GroupEntry.group_id == group_id, GroupEntry.kind == kind)
        .with_for_update()
        .execution_options(populate_existing=True)
    ).one()


def _require_owner_for_admin_entry(
    db: Session, group_id: str, kind: EntryKind, actor_id: str
) -> None:
    """管理者用のコードの操作なら、グループをロックして今もオーナーかを確かめる。

    管理者用のコードを配ることは管理者を増やすことにつながるので、オーナーにだけ許す
    (FR-041)。権限の依存はロックなしで読むので、その直後に権限を取り消されても
    進まないよう、ロックの後に確かめ直す。利用者用のコードは、メンバーも操作できる。
    グループのロックは入口のロックより先に取る。ほかの処理と同じ順にして、
    互いのロックを待ち合わないようにするためである。

    Args:
        db: DB の Session。
        group_id: グループの ID。
        kind: 入口の種別。
        actor_id: 操作する管理者の ID。

    Raises:
        ApiError: 403 `owner_required`。
    """
    if kind == "admin":
        lock_and_require_owner(db, group_id, actor_id)


def issue_code(db: Session, group_id: str, kind: EntryKind, *, actor_id: str) -> GroupEntry:
    """入口のコードを発行する。すでにあれば置き換える(FR-011、FR-014、FR-015)。

    行を上書きするので、それまでのコードは同時に使えなくなる。入力ミスの回数と
    無効化の理由も消し、通知が自然に消えるようにする(FR-035、R9)。入口のトークンは
    変えない。配った QR やリンクを使い続けられるようにするためである(FR-040)。

    Args:
        db: DB の Session。
        group_id: グループの ID。
        kind: 入口の種別。
        actor_id: 操作する管理者の ID。管理者用のコードでは、今もオーナーかを確かめる。

    Returns:
        新しいコードを持つ入口。

    Raises:
        ApiError: 403 `owner_required`(管理者用のコードで、権限の確認の後にオーナーで
            なくなった)。
    """
    _require_owner_for_admin_entry(db, group_id, kind, actor_id)
    entry = _lock_group_entry(db, group_id, kind)
    now = clock.utcnow()
    assign_new_code(db, entry)
    entry.code_issued_at = now
    entry.failed_attempts = 0
    entry.disabled_reason = None
    # 利用者用は施設で長く掲示して使うので、期限を設けない
    entry.expires_at = now + ADMIN_CODE_TTL if kind == "admin" else None
    db.commit()
    return entry


def disable_code(db: Session, group_id: str, kind: EntryKind, *, actor_id: str) -> GroupEntry:
    """入口のコードを無効にする(FR-016)。

    すでにコードがない入口では何も変えない。入力ミスで無効になった入口を手動の無効化で
    上書きすると、再発行するまで出し続けるはずの通知(FR-036)が消えてしまうためである。

    Args:
        db: DB の Session。
        group_id: グループの ID。
        kind: 入口の種別。
        actor_id: 操作する管理者の ID。管理者用のコードでは、今もオーナーかを確かめる。

    Returns:
        無効にした入口。

    Raises:
        ApiError: 403 `owner_required`(管理者用のコードで、権限の確認の後にオーナーで
            なくなった)。
    """
    _require_owner_for_admin_entry(db, group_id, kind, actor_id)
    entry = _lock_group_entry(db, group_id, kind)
    if entry.code is not None:
        entry.code = None
        entry.expires_at = None
        entry.disabled_reason = "manual"
    db.commit()
    return entry


def lock_entry(db: Session, token: str, kind: EntryKind) -> GroupEntry:
    """入口の行をロックして返す。

    同じ入口への入力を1件ずつ処理するためである。入力ミスの回数、同名の判定、
    申請の重複の確認を、ロックの中で最新の値に対して行える(R7)。

    Args:
        db: DB の Session。
        token: URL の入口のトークン。
        kind: 期待する入口の種別。

    Returns:
        ロックした入口。トランザクションが終わるまでロックを保つ。

    Raises:
        ApiError: 404 `not_found`。入口が存在しないか、種別が違う場合。
    """
    entry = db.scalar(
        select(GroupEntry)
        .where(GroupEntry.entry_token == token, GroupEntry.kind == kind)
        .with_for_update()
        # 同じ Session で先に読んだ値が残っていても、ロックの後の最新の値に置き換える
        .execution_options(populate_existing=True)
    )
    if entry is None:
        raise ApiError(404, errors.NOT_FOUND)
    return entry


def check_code(db: Session, entry: GroupEntry, code: str) -> None:
    """ロックした入口に対して、入力されたコードを照合する(FR-035)。

    一致しなければ回数を増やし、連続5回目でコードを無効にする。回数の更新は、
    エラーを返す前に commit する。エラーの応答ではトランザクションがロールバックされ、
    回数が残らないと何度でも試せてしまうためである。

    Args:
        db: DB の Session。
        entry: `lock_entry` でロックした入口。
        code: 入力されたコード。形式は問わない。

    Raises:
        ApiError: 409 `code_unavailable`(有効なコードがない、または今回の誤りで無効に
            なった)、400 `invalid_code`(コードの誤り)。
    """
    # 未発行、期限切れ、無効の間は照合しない。回数にも数えない
    if entry_status(entry) != "active":
        raise ApiError(409, errors.CODE_UNAVAILABLE)

    # コードは小文字で発行するので、大文字で入力されても受け付ける
    if code.lower() == entry.code:
        entry.failed_attempts = 0
        return

    entry.failed_attempts += 1
    disabled = entry.failed_attempts >= MAX_FAILED_ATTEMPTS
    if disabled:
        entry.code = None
        # 手動の無効化(disable_code)と同じく期限も消す。無効なコードに古い期限を残すと、
        # 画面が状態を見ずに期限を出したときに、使えるように見えてしまう
        entry.expires_at = None
        entry.disabled_reason = "too_many_failures"
    db.commit()
    if disabled:
        raise ApiError(409, errors.CODE_UNAVAILABLE)
    raise ApiError(400, errors.INVALID_CODE)


@dataclass
class ResidentStart:
    """利用者の入力の結果。

    Attributes:
        state: 新しい名前で登録したら `registered`、同名があり申請を作ったら `pending`。
        name: 登録したユーザー名。申請のときは None(既存の利用者の情報を返さないため)。
        device: 結びつけた、または申請した端末。
        token: 新しく発行した端末のトークン。既存の端末を使ったときは None。
    """

    state: Literal["registered", "pending"]
    name: str | None
    device: Device
    token: str | None


def _lock_device(db: Session, token: str | None) -> Device | None:
    """Cookie の端末をロックして返す。期限を過ぎた端末は、ないものとして扱う。

    入口のロックだけでは、同じ端末が別々のグループの入口へ同時に送信したときに
    重複を防げないので、端末の行もロックする。

    Args:
        db: DB の Session。
        token: 端末の Cookie の値。なければ None。

    Returns:
        ロックした端末。Cookie がない、一致しない、または有効期間を過ぎた場合は None。
    """
    if not token:
        return None
    device = db.scalar(
        select(Device)
        .where(Device.token_hash == hash_token(token))
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if device is None:
        return None
    if device.expires_at is not None and device.expires_at <= clock.utcnow():
        return None
    return device


def _has_pending_request(db: Session, device: Device) -> bool:
    """端末に、確認待ちの同名の申請があるかを返す。

    Args:
        db: DB の Session。
        device: 端末。

    Returns:
        確認待ちの申請があれば True。
    """
    return (
        db.scalar(
            select(NameRequest.id)
            .where(NameRequest.device_id == device.id, NameRequest.status == "pending")
            .limit(1)
        )
        is not None
    )


def start_resident(
    db: Session, entry_token: str, name: str, code: str, device_token: str | None
) -> ResidentStart:
    """入口からの利用者の入力を処理する(FR-017〜020)。

    順序は data-model.md の「入口からの入力(利用者)」のとおり。端末の確認は必ず
    入口のロックの中で行う。同じ端末から同時に送信されても、利用者や申請が
    重複しないようにするためである(FR-020)。

    Args:
        db: DB の Session。
        entry_token: URL の入口のトークン。
        name: 検証済みのユーザー名。
        code: 入力されたコード。
        device_token: 端末の Cookie の値。なければ None。

    Returns:
        入力の結果。

    Raises:
        ApiError: 404 `not_found`、409 `device_busy`、409 `code_unavailable`、
            400 `invalid_code`。
    """
    entry = lock_entry(db, entry_token, "resident")

    device = _lock_device(db, device_token)
    # コードの照合より先に確かめる。使用中の端末からの入力を入力ミスに数えないため
    if device is not None and (device.resident_id is not None or _has_pending_request(db, device)):
        raise ApiError(409, errors.DEVICE_BUSY)

    check_code(db, entry, code)

    now = clock.utcnow()
    token: str | None = None
    if device is None:
        token = new_token()
        ttl = get_settings().device_ttl_minutes
        device = Device(
            token_hash=hash_token(token),
            last_entry_id=entry.id,
            # 有効期間は作成時に決め、あとから延長しない(FR-019、R5)
            expires_at=now + timedelta(minutes=ttl) if ttl is not None else None,
        )
        db.add(device)
        db.flush()
    else:
        device.last_entry_id = entry.id
        device.last_seen_at = now
        # 新しく入力したので、以前の却下の案内は役目を終えている。確認済みにしておかないと、
        # あとで申請を取り下げたときなどに、古い案内がもう一度出てしまう
        db.execute(
            update(NameRequest)
            .where(
                NameRequest.device_id == device.id,
                NameRequest.status == "rejected",
                NameRequest.acknowledged_at.is_(None),
            )
            .values(acknowledged_at=now)
        )

    # 同じグループへの登録はすべてこの入口のロックを通るので、ここで見つからなければ
    # 同名の利用者が同時に作られることはない(FR-018)
    existing = db.scalar(
        select(Resident).where(Resident.group_id == entry.group_id, Resident.name == name)
    )
    if existing is None:
        resident = Resident(group_id=entry.group_id, name=name)
        db.add(resident)
        db.flush()
        device.resident_id = resident.id
        result = ResidentStart("registered", resident.name, device, token)
    else:
        # 本人が端末を替えたのか、同じ名前の別人なのかは、システムには分からない。
        # 既存の利用者には結びつけず、管理者の確認を待つ(SC-007)
        db.add(
            NameRequest(
                group_id=entry.group_id,
                resident_id=existing.id,
                device_id=device.id,
                status="pending",
            )
        )
        result = ResidentStart("pending", None, device, token)
    db.commit()
    return result
