"""グループの入口とコード(FR-009〜016、FR-039〜042)。"""

from typing import Any

from fastapi import APIRouter

from app.deps import CurrentMembership, Db
from app.services.entries import admin_entry_view, get_entries, resident_entry_view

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
