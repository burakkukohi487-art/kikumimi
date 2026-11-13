"""グループの入口とコード(FR-009〜016、FR-039〜042)。"""

from typing import Any

from fastapi import APIRouter, Request, Response
from sqlalchemy import select

from app import errors
from app.deps import DEVICE_COOKIE, CurrentMembership, Db, set_device_cookie
from app.errors import ApiError
from app.models import GroupEntry
from app.schemas import DeviceStateOut, EntryInfoOut, ResidentStartRequest
from app.services.entries import (
    admin_entry_view,
    get_entries,
    resident_entry_view,
    start_resident,
)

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


@router.post("/api/entries/{token}/resident", response_model_exclude_none=True)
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
