"""参加申請と同名の申請(FR-012、FR-013、FR-024〜030、FR-038)。"""

from fastapi import APIRouter
from sqlalchemy import select

from app.deps import CurrentAdmin, CurrentMembership, Db, OwnerMembership
from app.models import Admin, JoinRequest, NameRequest, Resident
from app.schemas import JoinRequestOut, MyJoinRequestOut, NameRequestOut
from app.services.requests import (
    decide_join_request,
    decide_name_request,
    my_join_requests,
)

router = APIRouter(tags=["requests"])


@router.get("/api/me/join-requests")
def list_my_join_requests(admin: CurrentAdmin, db: Db) -> list[MyJoinRequestOut]:
    """自分が出した参加申請の状態を返す。

    承認されるまで、グループ名と状態のほかは見せない(SC-011)。
    """
    return my_join_requests(db, admin)


@router.get("/api/groups/{group_id}/join-requests")
def list_join_requests(owner: OwnerMembership, db: Db) -> list[JoinRequestOut]:
    """未処理の参加申請を、申請順に返す。"""
    rows = db.execute(
        select(JoinRequest, Admin)
        .join(Admin, Admin.id == JoinRequest.admin_id)
        .where(JoinRequest.group_id == owner.group_id, JoinRequest.status == "pending")
        .order_by(JoinRequest.created_at, JoinRequest.id)
    )
    return [
        JoinRequestOut(id=r.id, name=a.name, email=a.email, created_at=r.created_at)
        for r, a in rows
    ]


@router.post("/api/groups/{group_id}/join-requests/{request_id}/approve")
def approve_join_request(request_id: str, owner: OwnerMembership, db: Db) -> dict[str, str]:
    """参加申請を承認し、申請者をメンバーにする。"""
    decide_join_request(db, owner.group_id, request_id, owner.admin, approve=True)
    return {"status": "approved"}


@router.post("/api/groups/{group_id}/join-requests/{request_id}/reject")
def reject_join_request(request_id: str, owner: OwnerMembership, db: Db) -> dict[str, str]:
    """参加申請を却下する。申請者は、有効なコードがあれば申請し直せる。"""
    decide_join_request(db, owner.group_id, request_id, owner.admin, approve=False)
    return {"status": "rejected"}


@router.get("/api/groups/{group_id}/name-requests")
def list_name_requests(member: CurrentMembership, db: Db) -> list[NameRequestOut]:
    """未処理の同名の申請を、申請順に返す。

    本人かどうかを入力した人に確かめるのは日々の業務なので、メンバーも扱える(FR-025)。
    """
    rows = db.execute(
        select(NameRequest, Resident.name)
        .join(Resident, Resident.id == NameRequest.resident_id)
        .where(NameRequest.group_id == member.group_id, NameRequest.status == "pending")
        .order_by(NameRequest.created_at, NameRequest.id)
    )
    return [NameRequestOut(id=r.id, name=name, created_at=r.created_at) for r, name in rows]


@router.post("/api/groups/{group_id}/name-requests/{request_id}/approve")
def approve_name_request(request_id: str, member: CurrentMembership, db: Db) -> dict[str, str]:
    """同名の申請を承認する。申請した端末が、既存の利用者として使えるようになる。"""
    decide_name_request(db, member.group_id, request_id, member.admin, approve=True)
    return {"status": "approved"}


@router.post("/api/groups/{group_id}/name-requests/{request_id}/reject")
def reject_name_request(request_id: str, member: CurrentMembership, db: Db) -> dict[str, str]:
    """同名の申請を却下する。端末には、見分けのつく名前の入力を案内する。"""
    decide_name_request(db, member.group_id, request_id, member.admin, approve=False)
    return {"status": "rejected"}
