"""管理グループと所属。"""

from sqlalchemy.orm import Session

from app.models import Admin, CareGroup, Membership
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
