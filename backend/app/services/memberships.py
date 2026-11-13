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
    db.execute(select(CareGroup.id).where(CareGroup.id == group_id).with_for_update())

    def current(admin_id: str) -> Membership | None:
        # 権限の確認で先に読んだ値ではなく、ロックの後の最新の値で判定する
        return db.scalar(
            select(Membership)
            .where(Membership.group_id == group_id, Membership.admin_id == admin_id)
            .execution_options(populate_existing=True)
        )

    requester = current(requester_id)
    if requester is None or requester.role != "owner":
        raise ApiError(403, errors.OWNER_REQUIRED)
    target = current(target_admin_id)
    if target is None:
        raise ApiError(404, errors.NOT_FOUND)

    if target.role == "owner" and role == "member":
        owners = db.scalar(
            select(func.count())
            .select_from(Membership)
            .where(Membership.group_id == group_id, Membership.role == "owner")
        )
        if owners <= 1:
            raise ApiError(409, errors.LAST_OWNER)
    target.role = role
    db.commit()
