"""管理グループと所属。"""

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import errors
from app.errors import ApiError
from app.models import Admin, CareGroup, Membership, Role
from app.services.entries import create_entries


def create_group(db: Session, admin: Admin, name: str) -> CareGroup:
    """グループを作り、作成者をオーナーにする(FR-007)。

    グループ、オーナーの所属、入口2つを同じトランザクションで作る。途中で失敗しても、
    オーナーのいないグループや入口のないグループが残らないようにするためである。

    Args:
        db: DB の Session。
        admin: 作成者。
        name: 検証済みのグループ名。

    Returns:
        作成したグループ。
    """
    group = CareGroup(name=name)
    db.add(group)
    db.flush()
    db.add(Membership(group_id=group.id, admin_id=admin.id, role="owner"))
    create_entries(db, group.id)
    db.commit()
    return group


def _lock_group(db: Session, group_id: str) -> None:
    """グループの行をロックする。

    オーナーの人数を数える操作(役割の変更、除外、脱退)を、グループごとに1件ずつ行う。

    Args:
        db: DB の Session。
        group_id: グループの ID。
    """
    db.execute(select(CareGroup.id).where(CareGroup.id == group_id).with_for_update())


def _current(db: Session, group_id: str, admin_id: str) -> Membership | None:
    """所属を、ロックの後の最新の値で読み直す。

    権限の確認で先に読んだ値のままだと、ロックを待つ間の変化を見落とすためである。

    Args:
        db: DB の Session。
        group_id: グループの ID。
        admin_id: 管理者の ID。

    Returns:
        所属。所属していなければ None。
    """
    return db.scalar(
        select(Membership)
        .where(Membership.group_id == group_id, Membership.admin_id == admin_id)
        .execution_options(populate_existing=True)
    )


def _owner_count(db: Session, group_id: str) -> int:
    """グループのオーナーの人数を数える。`_lock_group` の後に呼ぶ。

    Args:
        db: DB の Session。
        group_id: グループの ID。

    Returns:
        オーナーの人数。
    """
    return db.scalar(
        select(func.count())
        .select_from(Membership)
        .where(Membership.group_id == group_id, Membership.role == "owner")
    )


def remove_member(
    db: Session, group_id: str, requester_id: str, target_admin_id: str
) -> None:
    """管理者をグループから外す。自分を指定すれば脱退になる(FR-046)。

    他の管理者を外せるのはオーナーだけである(FR-041)。最後の1名のオーナーは外さない。
    外すとグループの情報を見られなくなるので、オーナーのいないグループが残ると誰も
    管理できなくなるためである。役割の変更と同じくグループの行をロックしてから数えるので、
    除外、脱退、権限の取り消しが同時に起きても、オーナーは必ず残る(FR-037)。

    Args:
        db: DB の Session。
        group_id: グループの ID。
        requester_id: 操作する管理者の ID。
        target_admin_id: 外す管理者の ID。`requester_id` と同じなら脱退。

    Raises:
        ApiError: 403 `owner_required`(他の管理者を外そうとしたがオーナーではない)、
            404 `not_found`(対象が所属していない)、409 `last_owner`。
    """
    _lock_group(db, group_id)
    requester = _current(db, group_id, requester_id)
    if requester is None:
        # ロックを待つ間に、自分が外されていた
        raise ApiError(404, errors.NOT_FOUND)
    if target_admin_id != requester_id and requester.role != "owner":
        raise ApiError(403, errors.OWNER_REQUIRED)
    target = _current(db, group_id, target_admin_id)
    if target is None:
        raise ApiError(404, errors.NOT_FOUND)
    if target.role == "owner" and _owner_count(db, group_id) <= 1:
        raise ApiError(409, errors.LAST_OWNER)
    db.delete(target)
    db.commit()


def change_role(
    db: Session, group_id: str, requester_id: str, target_admin_id: str, role: Role
) -> None:
    """所属する管理者の役割を変える(FR-034、FR-037)。

    `care_groups` の行をロックしてからオーナーの人数を数える。ロックがないと、2人の
    オーナーが互いの権限を同時に取り消したときに、どちらも「もう1人いる」と判断して、
    オーナーのいないグループができてしまう。

    Args:
        db: DB の Session。
        group_id: グループの ID。
        requester_id: 操作するオーナーの ID。
        target_admin_id: 役割を変える管理者の ID。
        role: 新しい役割。

    Raises:
        ApiError: 403 `owner_required`(ロックを待つ間に操作者がオーナーでなくなった)、
            404 `not_found`(対象が所属していない)、409 `last_owner`。
    """
    _lock_group(db, group_id)
    requester = _current(db, group_id, requester_id)
    if requester is None or requester.role != "owner":
        raise ApiError(403, errors.OWNER_REQUIRED)
    target = _current(db, group_id, target_admin_id)
    if target is None:
        raise ApiError(404, errors.NOT_FOUND)

    if target.role == "owner" and role == "member" and _owner_count(db, group_id) <= 1:
        raise ApiError(409, errors.LAST_OWNER)
    target.role = role
    db.commit()
