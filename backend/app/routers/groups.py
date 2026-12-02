"""管理グループ(FR-007、FR-008)。"""

from fastapi import APIRouter
from sqlalchemy import select

from app.deps import CurrentAdmin, CurrentMembership, Db, OwnerMembership
from app.models import Admin, CareGroup, Membership, Resident
from app.schemas import (
    GroupCreate,
    GroupOut,
    MemberOut,
    NotificationsOut,
    ResidentOut,
    RoleUpdate,
)
from app.services.memberships import change_role, create_group, remove_member
from app.services.requests import notifications, remove_resident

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


@router.delete("/{group_id}/residents/{resident_id}", status_code=204)
def delete_resident(resident_id: str, member: CurrentMembership, db: Db) -> None:
    """利用者の登録を解除する(FR-047)。

    利用者の登録や変更は日々の業務なので、メンバーも行える(FR-041)。
    """
    remove_resident(db, member.group_id, resident_id)


@router.get("/{group_id}/notifications")
def get_notifications(member: CurrentMembership, db: Db) -> NotificationsOut:
    """管理画面に出す通知を返す。画面は30秒ごとに取得し直す(R9)。"""
    return notifications(db, member)


@router.get("/{group_id}/members")
def list_members(member: CurrentMembership, db: Db) -> list[MemberOut]:
    """グループに所属する管理者を、所属した順に返す。

    メンバーも見られる。誰と一緒に見守っているかを知ることは日々の業務に要り、
    見るだけでは管理者の登録や変更にあたらないためである(FR-041)。権限の付与と
    取り消しは、引き続きオーナーに限る。
    """
    rows = db.execute(
        select(Membership, Admin)
        .join(Admin, Admin.id == Membership.admin_id)
        .where(Membership.group_id == member.group_id)
        .order_by(Membership.created_at, Admin.email)
    )
    return [
        MemberOut(admin_id=m.admin_id, name=a.name, email=a.email, role=m.role) for m, a in rows
    ]


@router.delete("/{group_id}/members/{admin_id}", status_code=204)
def delete_member(admin_id: str, owner: OwnerMembership, db: Db) -> None:
    """管理者をグループから外す(FR-046)。

    管理者を減らすことも管理者の変更なので、オーナーに限る(FR-041)。最後のオーナーは外せない。
    """
    remove_member(db, owner.group_id, owner.admin_id, admin_id)


@router.post("/{group_id}/leave", status_code=204)
def leave_group(member: CurrentMembership, db: Db) -> None:
    """自分でグループを抜ける(FR-046)。最後のオーナーは抜けられない。"""
    remove_member(db, member.group_id, member.admin_id, member.admin_id)


@router.put("/{group_id}/members/{admin_id}/role")
def put_member_role(
    admin_id: str, body: RoleUpdate, owner: OwnerMembership, db: Db
) -> MemberOut:
    """所属する管理者にオーナー権限を付与、または取り消す(FR-034)。

    自分の権限も取り消せるが、最後のオーナーの権限は取り消せない(FR-037)。
    """
    change_role(db, owner.group_id, owner.admin_id, admin_id, body.role)
    target = db.get(Admin, admin_id)
    return MemberOut(admin_id=admin_id, name=target.name, email=target.email, role=body.role)
