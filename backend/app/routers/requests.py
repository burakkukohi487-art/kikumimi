"""参加申請(FR-012、FR-013、FR-038)。"""

from fastapi import APIRouter
from sqlalchemy import select

from app.deps import CurrentAdmin, Db, OwnerMembership
from app.models import Admin, JoinRequest
from app.schemas import JoinRequestOut, MyJoinRequestOut
from app.services.requests import decide_join_request, my_join_requests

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
        select(JoinRequest, Admin.email)
        .join(Admin, Admin.id == JoinRequest.admin_id)
        .where(JoinRequest.group_id == owner.group_id, JoinRequest.status == "pending")
        .order_by(JoinRequest.created_at, JoinRequest.id)
    )
    return [JoinRequestOut(id=r.id, email=email, created_at=r.created_at) for r, email in rows]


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
