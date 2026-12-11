"""利用者の端末からの、体調の記録と要望(005)。

どの API も、端末に結びついた利用者(`CurrentResident`)からだけ受け付ける(FR-023)。
記録と要望のグループは、送信の内容ではなく利用者から決める。
"""

from fastapi import APIRouter, Response

from app.deps import CurrentResident, Db
from app.schemas import DeviceHomeOut, WishCreate, WishCreatedOut
from app.services.health_checks import checked_today
from app.services.wishes import create_wish, recent_wishes

router = APIRouter(prefix="/api/device", tags=["device-forms"])


@router.get("/home")
def get_home(resident: CurrentResident, db: Db) -> DeviceHomeOut:
    """利用者の画面に出す、今日の記録の有無と24時間以内の要望を返す(FR-005、FR-027)。"""
    return DeviceHomeOut(
        checked_today=checked_today(db, resident.id),
        wishes=recent_wishes(db, resident.id),
    )


@router.post("/wishes", status_code=201)
def post_wish(
    body: WishCreate, resident: CurrentResident, response: Response, db: Db
) -> WishCreatedOut:
    """要望を受け付ける(FR-007)。

    保存済みの送信が重ねて届いたら、新しく保存せず 200 で先の要望を返す(FR-019)。
    画面はどちらでも「職員さんに伝えました」を出せる。
    """
    wish, created = create_wish(db, resident, body)
    if not created:
        response.status_code = 200
    return WishCreatedOut(id=wish.id)
