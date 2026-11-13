"""管理グループ(FR-007、FR-008)。"""

from fastapi import APIRouter
from sqlalchemy import select

from app.deps import CurrentAdmin, CurrentMembership, Db
from app.models import CareGroup, Membership, Resident
from app.schemas import GroupCreate, GroupOut, ResidentOut
from app.services.memberships import create_group

router = APIRouter(prefix="/api/groups", tags=["groups"])


@router.get("")
def list_groups(admin: CurrentAdmin, db: Db) -> list[GroupOut]:
    """所属するグループを、作成順に返す。申請中のグループは含めない。"""
    rows = db.execute(
        select(CareGroup, Membership.role)
        .join(Membership, Membership.group_id == CareGroup.id)
        .where(Membership.admin_id == admin.id)
        .order_by(CareGroup.created_at, CareGroup.id)
    )
    return [GroupOut(id=g.id, name=g.name, role=role) for g, role in rows]


@router.post("", status_code=201)
def post_group(body: GroupCreate, admin: CurrentAdmin, db: Db) -> GroupOut:
    """グループを作り、作成者をオーナーにする。"""
    group = create_group(db, admin, body.name)
    return GroupOut(id=group.id, name=group.name, role="owner")


@router.get("/{group_id}")
def get_group(member: CurrentMembership) -> GroupOut:
    """所属するグループを返す。"""
    return GroupOut(id=member.group.id, name=member.group.name, role=member.role)


@router.get("/{group_id}/residents")
def list_residents(member: CurrentMembership, db: Db) -> list[ResidentOut]:
    """グループの利用者を、登録順に返す。

    パスのグループへの所属を確かめた上で、そのグループの利用者だけを返す(FR-031)。
    同名の申請中の端末は利用者ではないので、ここには含まれない。
    """
    rows = db.scalars(
        select(Resident)
        .where(Resident.group_id == member.group_id)
        .order_by(Resident.created_at, Resident.id)
    )
    return [ResidentOut(id=r.id, name=r.name, created_at=r.created_at) for r in rows]
