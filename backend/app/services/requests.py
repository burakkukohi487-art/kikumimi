"""端末の状態と、同名の申請・参加申請。"""

from sqlalchemy import case, delete, func, select, update
from sqlalchemy.orm import Session

from app import clock, errors
from app.errors import ApiError
from app.models import (
    Admin,
    Device,
    GroupEntry,
    HealthCheck,
    JoinRequest,
    Membership,
    NameRequest,
    Resident,
    Wish,
)
from app.schemas import (
    DeviceStateOut,
    JoinResultOut,
    JoinStatusOut,
    MyJoinRequestOut,
    NotificationsOut,
)
from app.services.entries import check_code, lock_entry
from app.services.ownership import lock_and_require_owner


def device_state(db: Session, device: Device | None) -> DeviceStateOut:
    """端末の状態を判定する。

    判定の順は data-model.md の「端末の状態」のとおり。確認待ちと却下では、
    既存の利用者の情報を返さない(FR-030)。

    Args:
        db: DB の Session。
        device: Cookie から見つけた有効な端末。Cookie がない、一致しない、または
            有効期間を過ぎた場合は None。

    Returns:
        端末の状態。
    """
    if device is None:
        return DeviceStateOut(state="none")
    if device.resident is not None:
        return DeviceStateOut(state="registered", name=device.resident.name)

    statuses = set(
        db.scalars(
            select(NameRequest.status).where(
                NameRequest.device_id == device.id,
                # 確認済みの却下は、案内を出し終えているので除く
                (NameRequest.status == "pending")
                | ((NameRequest.status == "rejected") & NameRequest.acknowledged_at.is_(None)),
            )
        )
    )
    if "pending" in statuses:
        return DeviceStateOut(state="pending")
    entry_token = device.last_entry.entry_token
    if "rejected" in statuses:
        # 新しく入力すると以前の却下は確認済みになるので(services/entries.py)、
        # ここに残っているのは最新の申請の却下だけである
        return DeviceStateOut(state="rejected", entry_token=entry_token)
    return DeviceStateOut(state="unregistered", entry_token=entry_token)


def create_join_request(db: Session, entry_token: str, code: str, admin: Admin) -> JoinResultOut:
    """管理者用の入口からの参加申請を処理する(FR-012、FR-013)。

    入口の行ロックの中で、コードの照合、所属の確認、未処理の申請の確認を行う。
    同じ管理者が同時に送信しても、未処理の申請が重複しないようにするためである。

    Args:
        db: DB の Session。
        entry_token: URL の入口のトークン。
        code: 入力されたコード。
        admin: 申請する管理者。

    Returns:
        グループ名と申請の状態。申請者には、それ以外のグループの情報を返さない。

    Raises:
        ApiError: 404 `not_found`、409 `code_unavailable`、400 `invalid_code`。
    """
    entry = lock_entry(db, entry_token, "admin")
    check_code(db, entry, code)
    group_name = entry.group.name

    if db.get(Membership, {"group_id": entry.group_id, "admin_id": admin.id}) is not None:
        # 入力ミスの回数を0に戻した結果を残す
        db.commit()
        return JoinResultOut(group_name=group_name, status="already_member")

    pending = db.scalar(
        select(JoinRequest.id).where(
            JoinRequest.group_id == entry.group_id,
            JoinRequest.admin_id == admin.id,
            JoinRequest.status == "pending",
        )
    )
    if pending is None:
        db.add(JoinRequest(group_id=entry.group_id, admin_id=admin.id, status="pending"))
    db.commit()
    return JoinResultOut(group_name=group_name, status="pending")


def join_status(db: Session, entry_token: str, admin: Admin) -> JoinStatusOut:
    """管理者用の入口での、自分の参加の状態を返す(FR-045)。

    参加済みや申請中の管理者が、コードを入力して初めて状態を知るのは不便なので、
    入口を開いた時点で知らせる。グループ名は、すでに知っている管理者にだけ返す。
    却下された管理者は申請し直せるので `none` とする。

    Args:
        db: DB の Session。
        entry_token: URL の入口のトークン。
        admin: ログイン中の管理者。

    Returns:
        参加の状態。

    Raises:
        ApiError: 404 `not_found`。入口が存在しないか、利用者用の場合。
    """
    entry = db.scalar(
        select(GroupEntry).where(GroupEntry.entry_token == entry_token, GroupEntry.kind == "admin")
    )
    if entry is None:
        raise ApiError(404, errors.NOT_FOUND)
    if db.get(Membership, {"group_id": entry.group_id, "admin_id": admin.id}) is not None:
        return JoinStatusOut(
            status="already_member", group_name=entry.group.name, group_id=entry.group_id
        )
    pending = db.scalar(
        select(JoinRequest.id).where(
            JoinRequest.group_id == entry.group_id,
            JoinRequest.admin_id == admin.id,
            JoinRequest.status == "pending",
        )
    )
    if pending is not None:
        return JoinStatusOut(status="pending", group_name=entry.group.name)
    return JoinStatusOut(status="none")


def decide_join_request(
    db: Session, group_id: str, request_id: str, decided_by: Admin, *, approve: bool
) -> None:
    """参加申請を承認または却下する。

    `UPDATE ... WHERE status='pending'` の更新件数で、最初の処理だけを有効にする(R7)。
    2人のオーナーが同時に承認と却下を押しても、結果が1つに決まる。
    コードが失効した後でも処理できる。申請はコードが有効な間に受け付けたものだからである。

    Args:
        db: DB の Session。
        group_id: パスのグループの ID。申請は必ずこのグループの中で探す。
        request_id: 申請の ID。
        decided_by: 処理するオーナー。
        approve: 承認なら True、却下なら False。

    Raises:
        ApiError: 403 `owner_required`(権限の確認の後で、オーナーでなくなった)、
            404 `not_found`(このグループの申請ではない)、409 `already_decided`。
    """
    # 承認は管理者を増やす操作なので、オーナーにだけ許す(FR-041)。権限の依存はロックなしで
    # 読むので、その直後に権限を取り消されても進まないよう、ロックの後に確かめ直す
    lock_and_require_owner(db, group_id, decided_by.id)
    updated = db.execute(
        update(JoinRequest)
        .where(
            JoinRequest.id == request_id,
            JoinRequest.group_id == group_id,
            JoinRequest.status == "pending",
        )
        .values(
            status="approved" if approve else "rejected",
            decided_by=decided_by.id,
            decided_at=clock.utcnow(),
        )
    ).rowcount
    if updated == 0:
        db.rollback()
        exists = db.scalar(
            select(JoinRequest.id).where(
                JoinRequest.id == request_id, JoinRequest.group_id == group_id
            )
        )
        # 他のグループの申請の ID は、存在しない ID と同じ応答にする(FR-031)
        if exists is None:
            raise ApiError(404, errors.NOT_FOUND)
        raise ApiError(409, errors.ALREADY_DECIDED)

    if approve:
        admin_id = db.scalar(select(JoinRequest.admin_id).where(JoinRequest.id == request_id))
        if db.get(Membership, {"group_id": group_id, "admin_id": admin_id}) is None:
            # 招待で加わった管理者はメンバーから始める。オーナーにするかは別に決める(FR-034)
            db.add(Membership(group_id=group_id, admin_id=admin_id, role="member"))
    db.commit()


def decide_name_request(
    db: Session, group_id: str, request_id: str, decided_by: Admin, *, approve: bool
) -> None:
    """同名の申請を承認または却下する(FR-026〜028)。

    承認すると、申請した端末が既存の利用者として使えるようになり、それまでの端末は
    登録を失う(FR-027)。却下すると、端末に別の名前の入力を案内する。

    Args:
        db: DB の Session。
        group_id: パスのグループの ID。申請は必ずこのグループの中で探す。
        request_id: 申請の ID。
        decided_by: 処理する管理者。
        approve: 承認なら True、却下なら False。

    Raises:
        ApiError: 404 `not_found`(このグループの申請ではない)、409 `already_decided`、
            409 `device_expired`(承認しようとした申請の端末が、有効期間を過ぎている)。
    """
    request = db.scalar(
        select(NameRequest).where(NameRequest.id == request_id, NameRequest.group_id == group_id)
    )
    if request is None:
        # 他のグループの申請の ID は、存在しない ID と同じ応答にする(FR-031)
        raise ApiError(404, errors.NOT_FOUND)

    # 同じ利用者への別々の申請が同時に承認されても、端末の付け替えを1件ずつ行う(FR-020)
    db.execute(select(Resident.id).where(Resident.id == request.resident_id).with_for_update())

    if approve and request.status == "pending":
        expires_at = db.scalar(select(Device.expires_at).where(Device.id == request.device_id))
        if expires_at is not None and expires_at <= clock.utcnow():
            # 有効期間を過ぎた端末は、承認しても使えない(FR-019)。承認すると旧端末の登録まで
            # 外れ、どの端末からもその利用者として使えなくなるので、何も変えずに拒む。
            # 申請は確認待ちのまま残し、管理者に却下してもらう
            db.rollback()
            raise ApiError(409, errors.DEVICE_EXPIRED)

    # 最初の処理だけを有効にする(FR-026)。端末が先に取り下げていた場合も、ここで0件になる
    updated = db.execute(
        update(NameRequest)
        .where(NameRequest.id == request_id, NameRequest.status == "pending")
        .values(
            status="approved" if approve else "rejected",
            decided_by=decided_by.id,
            decided_at=clock.utcnow(),
        )
    ).rowcount
    if updated == 0:
        db.rollback()
        raise ApiError(409, errors.ALREADY_DECIDED)

    if approve:
        # 先に旧端末の登録を外す。逆の順では、1人の利用者に2台が結びつく瞬間ができ、
        # `resident_id` の UNIQUE に違反する
        db.execute(
            update(Device)
            .where(Device.resident_id == request.resident_id)
            .values(resident_id=None)
        )
        db.execute(
            update(Device)
            .where(Device.id == request.device_id)
            .values(resident_id=request.resident_id)
        )
    db.commit()


def remove_resident(db: Session, group_id: str, resident_id: str) -> None:
    """利用者の登録を解除する(FR-047)。

    利用者の記録と、その利用者への同名の申請、体調の記録、要望を削除し(005 FR-022)、
    結びついていた端末を未登録に戻す。端末の記録は残すので、端末は次に開いたときに
    同じ入口の入力画面になる。

    先に利用者用の入口の行をロックする。入口からの入力(start_resident)と同じ順でロックし、
    同じ名前の入力と同時に起きても、消した利用者への申請が作られないようにするためである。
    次に利用者の行をロックし、同名の申請の承認(decide_name_request)と直列にする。

    Args:
        db: DB の Session。
        group_id: パスのグループの ID。利用者は必ずこのグループの中で探す。
        resident_id: 利用者の ID。

    Raises:
        ApiError: 404 `not_found`(このグループの利用者ではない)。
    """
    db.execute(
        select(GroupEntry.id)
        .where(GroupEntry.group_id == group_id, GroupEntry.kind == "resident")
        .with_for_update()
    )
    found = db.scalar(
        select(Resident.id)
        .where(Resident.id == resident_id, Resident.group_id == group_id)
        .with_for_update()
    )
    if found is None:
        # 他のグループの利用者の ID は、存在しない ID と同じ応答にする(FR-031)
        db.rollback()
        raise ApiError(404, errors.NOT_FOUND)
    db.execute(delete(NameRequest).where(NameRequest.resident_id == resident_id))
    db.execute(delete(HealthCheck).where(HealthCheck.resident_id == resident_id))
    db.execute(delete(Wish).where(Wish.resident_id == resident_id))
    db.execute(update(Device).where(Device.resident_id == resident_id).values(resident_id=None))
    db.execute(delete(Resident).where(Resident.id == resident_id))
    db.commit()


def withdraw_name_request(db: Session, device: Device) -> None:
    """端末の未処理の申請を取り下げる。対象がなくても何もしない。

    管理者が同時に承認していた場合は、先に行われたほうが有効になる。

    Args:
        db: DB の Session。
        device: 取り下げる端末。
    """
    db.execute(
        update(NameRequest)
        .where(NameRequest.device_id == device.id, NameRequest.status == "pending")
        .values(status="withdrawn")
    )
    db.commit()


def acknowledge_rejection(db: Session, device: Device) -> None:
    """却下の案内を、端末が確認したことにする。対象がなくても何もしない。

    却下した時点では確認済みにしない。案内を読む前に画面を開き直しても、案内が消えない
    ようにするためである。ふだんは、別の名前でコードの照合を通ったときに
    `start_resident` が確認済みにするので、画面からは呼ばない(FR-028)。

    Args:
        db: DB の Session。
        device: 却下された端末。
    """
    db.execute(
        update(NameRequest)
        .where(
            NameRequest.device_id == device.id,
            NameRequest.status == "rejected",
            NameRequest.acknowledged_at.is_(None),
        )
        .values(acknowledged_at=clock.utcnow())
    )
    db.commit()


def my_join_requests(db: Session, admin: Admin) -> list[MyJoinRequestOut]:
    """自分が出した参加申請を、グループごとに最新の1件だけ返す。

    却下の後で申請し直したときに、古い却下と新しい申請を並べて見せないためである。

    Args:
        db: DB の Session。
        admin: ログイン中の管理者。

    Returns:
        申請の一覧。新しいものが先。
    """
    rows = db.scalars(
        select(JoinRequest)
        .where(JoinRequest.admin_id == admin.id)
        # 未処理の申請は、同じグループへの処理済みの申請より必ず新しい。作成時刻が
        # 秒まで同じでも取り違えないよう、未処理を先に並べる
        .order_by(
            (JoinRequest.status == "pending").desc(),
            JoinRequest.created_at.desc(),
            JoinRequest.decided_at.desc(),
        )
    ).all()
    latest: dict[str, JoinRequest] = {}
    for row in rows:
        latest.setdefault(row.group_id, row)
    return [
        MyJoinRequestOut(
            id=r.id, group_name=r.group.name, status=r.status, created_at=r.created_at
        )
        for r in sorted(latest.values(), key=lambda r: r.created_at, reverse=True)
    ]


def notifications(db: Session, member: Membership) -> NotificationsOut:
    """グループの通知を導出する(FR-013、FR-025、FR-036、R9、005 FR-015)。

    通知のテーブルは持たない。未処理の申請、無効になった入口、未確認の体調の記録から
    毎回数えるので、処理や再発行、確認が済むと通知は自然に消える。

    Args:
        db: DB の Session。
        member: 通知を見る管理者の所属。

    Returns:
        通知。参加申請の件数は、処理できるオーナーにだけ実数を返す。体調の記録の件数は
        オーナーとメンバーのどちらにも実数を返す。
    """
    pending_join = 0
    if member.role == "owner":
        pending_join = db.scalar(
            select(func.count())
            .select_from(JoinRequest)
            .where(JoinRequest.group_id == member.group_id, JoinRequest.status == "pending")
        )
    pending_name = db.scalar(
        select(func.count())
        .select_from(NameRequest)
        .where(NameRequest.group_id == member.group_id, NameRequest.status == "pending")
    )
    # 入力ミスによる無効化は、管理者用の入口の分もメンバーに知らせる(FR-036)。
    # 手動の無効化は管理者が自分で行ったことなので、通知しない
    disabled = set(
        db.scalars(
            select(GroupEntry.kind).where(
                GroupEntry.group_id == member.group_id,
                GroupEntry.disabled_reason == "too_many_failures",
            )
        )
    )
    # 要望は所属する誰もが対応できるので、オーナーとメンバーに同じ実数を返す(005 FR-015)
    open_wishes = db.scalar(
        select(func.count())
        .select_from(Wish)
        .where(Wish.group_id == member.group_id, Wish.status == "open")
    )
    # 未確認の記録の数と、そのうちマイナスの答えを含むものの数を1回の問い合わせで数える
    # (005 FR-015、research R7)。`(group_id, confirmed_at)` の索引で絞り込める
    unconfirmed, unconfirmed_negative = db.execute(
        select(
            func.count(),
            func.coalesce(func.sum(case((HealthCheck.has_negative, 1), else_=0)), 0),
        ).where(HealthCheck.group_id == member.group_id, HealthCheck.confirmed_at.is_(None))
    ).one()
    return NotificationsOut(
        pending_join_requests=pending_join,
        pending_name_requests=pending_name,
        disabled_entries=[kind for kind in ("resident", "admin") if kind in disabled],
        open_wishes=open_wishes,
        unconfirmed_health_checks=unconfirmed,
        # MySQL の SUM は Decimal を返すので int にそろえる
        unconfirmed_negative_health_checks=int(unconfirmed_negative),
    )
