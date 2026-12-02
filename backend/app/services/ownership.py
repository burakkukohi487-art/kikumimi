"""グループのロックと、ロックの後のオーナーの確認。

権限の依存(`deps.owner_membership`)は、リクエストの初めにロックなしで所属を読む。
そのため、依存を通った直後に他のオーナーが権限を取り消したり、グループから外したりすると、
もうオーナーではない管理者の操作がそのまま進んでしまう。オーナーにだけ許す操作は、
グループの行をロックしてから所属を読み直し、今もオーナーかを確かめる(FR-041)。
"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import errors
from app.errors import ApiError
from app.models import CareGroup, Membership


def lock_group(db: Session, group_id: str) -> None:
    """グループの行をロックする。

    オーナーの人数や役割に関わる操作(役割の変更、除外、脱退、オーナーにだけ許す操作)を、
    グループごとに1件ずつ行うため。

    Args:
        db: DB の Session。
        group_id: グループの ID。
    """
    db.execute(select(CareGroup.id).where(CareGroup.id == group_id).with_for_update())


def current_membership(db: Session, group_id: str, admin_id: str) -> Membership | None:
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


def lock_and_require_owner(db: Session, group_id: str, admin_id: str) -> Membership:
    """グループの行をロックし、操作する管理者が今もオーナーかを確かめる。

    Args:
        db: DB の Session。
        group_id: グループの ID。
        admin_id: 操作する管理者の ID。

    Returns:
        オーナーとしての所属。ロックはトランザクションが終わるまで保つ。

    Raises:
        ApiError: 403 `owner_required`。ロックを待つ間に、オーナーでなくなったか、
            グループから外された場合。
    """
    lock_group(db, group_id)
    member = current_membership(db, group_id, admin_id)
    if member is None or member.role != "owner":
        db.rollback()
        raise ApiError(403, errors.OWNER_REQUIRED)
    return member
