"""管理画面の要望(005 US2、US3。FR-009〜012)。

要望の対応は日々の業務なので、オーナーに限らず所属する管理者が扱える。
"""

from typing import Annotated

from fastapi import APIRouter, Query

from app.deps import CurrentMembership, Db
from app.models import WishStatus
from app.schemas import WishPageOut
from app.services.wishes import list_wishes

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
