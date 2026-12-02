"""グループの入口とコード(FR-009〜016、FR-039〜042)。"""

from typing import Any

from fastapi import APIRouter, Request, Response
from sqlalchemy import select

from app import errors
from app.deps import (
    DEVICE_COOKIE,
    CurrentAdmin,
    CurrentMembership,
    Db,
    NoAdminLoggedIn,
    OwnerMembership,
    set_device_cookie,
)
from app.errors import ApiError
from app.models import GroupEntry
from app.schemas import (
    AdminEntryOut,
    DeviceStateOut,
    EntryInfoOut,
    JoinRequestCreate,
    JoinResultOut,
    JoinStatusOut,
    ResidentEntryOut,
    ResidentStartRequest,
)
from app.services.entries import (
    admin_entry_view,
    disable_code,
    get_entries,
    issue_code,
    resident_entry_view,
    start_resident,
)
from app.services.requests import create_join_request, join_status

router = APIRouter(tags=["entries"])


@router.get("/api/groups/{group_id}/entries")
def list_entries(member: CurrentMembership, db: Db) -> dict[str, Any]:
    """グループの入口とコードを返す。

    管理者用の入口はオーナーにのみ含める(FR-039)。画面で隠すだけでは、
    API を直接呼べば見えてしまうためである(FR-033)。
    """
    entries = get_entries(db, member.group_id)
    body: dict[str, Any] = {"resident": resident_entry_view(entries["resident"]).model_dump()}
    if member.role == "owner":
        body["admin"] = admin_entry_view(entries["admin"]).model_dump(mode="json")
    return body


@router.post("/api/groups/{group_id}/entries/resident/issue")
def issue_resident_code(member: CurrentMembership, db: Db) -> ResidentEntryOut:
    """利用者用のコードを発行し直す。それまでのコードは使えなくなる(FR-015)。

    メンバーも行える。利用者の登録は日々の業務で、オーナーがいないと進まないのでは困るためである。
    """
    entry = issue_code(db, member.group_id, "resident", actor_id=member.admin_id)
    return resident_entry_view(entry)


@router.post("/api/groups/{group_id}/entries/resident/disable")
def disable_resident_code(member: CurrentMembership, db: Db) -> ResidentEntryOut:
    """利用者用のコードを無効にする(FR-016)。"""
    entry = disable_code(db, member.group_id, "resident", actor_id=member.admin_id)
    return resident_entry_view(entry)


@router.post("/api/groups/{group_id}/entries/admin/issue")
def issue_admin_code(owner: OwnerMembership, db: Db) -> AdminEntryOut:
    """管理者用のコードを発行する。30分だけ使える(FR-011)。

    管理者を増やすことは利用者の情報を見られる人を増やすことなので、オーナーに限る(FR-041)。
    """
    return admin_entry_view(issue_code(db, owner.group_id, "admin", actor_id=owner.admin_id))


@router.post("/api/groups/{group_id}/entries/admin/disable")
def disable_admin_code(owner: OwnerMembership, db: Db) -> AdminEntryOut:
    """管理者用のコードを無効にする(FR-016)。"""
    return admin_entry_view(disable_code(db, owner.group_id, "admin", actor_id=owner.admin_id))


@router.get("/api/entries/{token}/join", response_model_exclude_none=True)
def get_join_status(token: str, admin: CurrentAdmin, db: Db) -> JoinStatusOut:
    """管理者用の入口での、コードを入力する前の自分の状態を返す(FR-045)。"""
    return join_status(db, token, admin)


@router.post("/api/entries/{token}/join")
def post_join(
    token: str, body: JoinRequestCreate, admin: CurrentAdmin, response: Response, db: Db
) -> JoinResultOut:
    """管理者が、管理者用の入口からグループへの参加を申請する(FR-012)。

    申請を受け付けたら 202、すでに所属していれば 200 を返す。所属はオーナーの承認で決まる。
    """
    result = create_join_request(db, token, body.code, admin)
    response.status_code = 200 if result.status == "already_member" else 202
    return result


@router.get("/api/entries/{token}")
def get_entry(token: str, db: Db) -> EntryInfoOut:
    """入口の種別を返す。

    画面が、入口が存在するかと、利用者用か管理者用かを確かめるために使う。
    グループ名は返さない(FR-040)。
    """
    kind = db.scalar(select(GroupEntry.kind).where(GroupEntry.entry_token == token))
    if kind is None:
        raise ApiError(404, errors.NOT_FOUND)
    return EntryInfoOut(kind=kind)


@router.post(
    "/api/entries/{token}/resident",
    response_model_exclude_none=True,
    dependencies=[NoAdminLoggedIn],
)
def post_resident(
    token: str, body: ResidentStartRequest, request: Request, response: Response, db: Db
) -> DeviceStateOut:
    """利用者がユーザー名とコードを入力して、利用を始める(FR-017)。

    新しい名前なら 201 で登録し、同名があれば 202 で管理者の確認を待つ。
    どちらでも端末の Cookie を発行する。
    """
    cookie_token = request.cookies.get(DEVICE_COOKIE)
    result = start_resident(db, token, body.name, body.code, cookie_token)
    # 既存の端末を使ったときも、期限を延ばすために Cookie を付け直す
    set_device_cookie(response, result.token or cookie_token or "", result.device)
    response.status_code = 201 if result.state == "registered" else 202
    return DeviceStateOut(state=result.state, name=result.name)
