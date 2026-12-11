"""管理画面の要望(005 US2、US3。FR-009〜012)。

要望の対応は日々の業務なので、オーナーに限らず所属する管理者が扱える。
"""

from typing import Annotated

from fastapi import APIRouter, Query

from app.deps import CurrentMembership, Db
from app.models import WishStatus
from app.schemas import WishOut, WishPageOut
from app.services.wishes import list_wishes, mark_done, reopen

router = APIRouter(prefix="/api/groups/{group_id}/wishes", tags=["wishes"])


@router.get("")
def get_wishes(
    member: CurrentMembership,
    db: Db,
    status: WishStatus,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> WishPageOut:
    """グループの要望を、未対応か対応済みかで分けて返す(FR-012)。

    `status` は必須にする。未対応と対応済みは並べ方が違い(research R8)、画面も別々に
    読み込むので、混ぜて返す使い道がないためである。
    """
    return list_wishes(db, member.group_id, status, offset, limit)


@router.post("/{wish_id}/done")
def post_done(wish_id: str, member: CurrentMembership, db: Db) -> WishOut:
    """要望を対応済みにする(FR-009〜011)。

    ほかの管理者が先に対応していたら 409 `already_done`。画面は一覧を取得し直す。
    """
    return mark_done(db, member.group_id, wish_id, member.admin)


@router.post("/{wish_id}/reopen")
def post_reopen(wish_id: str, member: CurrentMembership, db: Db) -> WishOut:
    """対応済みの要望を未対応に戻す。すでに未対応なら 409 `already_open`。"""
    return reopen(db, member.group_id, wish_id)
