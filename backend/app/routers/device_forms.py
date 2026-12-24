"""利用者の端末からの体調の記録と要望(005)。

すべて権限「利用者」(端末に結びついた利用者)で受け付ける。グループは端末の利用者から
決め、パスや本文では受け取らない。他のグループの記録を作らせないためである(FR-024)。
"""

from fastapi import APIRouter, Response

from app.deps import CurrentResident, Db
from app.schemas import (
    DeviceHealthQuestionsOut,
    DeviceHomeOut,
    DeviceQuestionOut,
    HealthCheckCreate,
    HealthCheckCreatedOut,
    WishCreate,
    WishCreatedOut,
)
from app.services import health_checks, wishes
from app.services.health_questions import current_set

router = APIRouter(prefix="/api/device", tags=["device-forms"])


@router.get("/home")
def home(resident: CurrentResident, db: Db) -> DeviceHomeOut:
    """利用者の `/home` に出す、今日の記録の有無と24時間以内の要望を返す(FR-005、FR-027)。"""
    return DeviceHomeOut(
        checked_today=health_checks.checked_today(db, resident.id),
        wishes=wishes.recent_wishes(db, resident.id),
    )


@router.get("/health-questions")
def health_questions(resident: CurrentResident, db: Db) -> DeviceHealthQuestionsOut:
    """グループの今の質問を返す。

    画面は開いたときに1回取得し、送るまでこの質問を使う(contracts/screens.md)。
    """
    question_set = current_set(db, resident.group_id)
    return DeviceHealthQuestionsOut(
        question_set_id=question_set.id,
        questions=[
            DeviceQuestionOut(text=q["text"], choices=[c["text"] for c in q["choices"]])
            for q in question_set.questions
        ],
    )


@router.post("/health-checks", status_code=201)
def create_health_check(
    body: HealthCheckCreate, resident: CurrentResident, db: Db, response: Response
) -> HealthCheckCreatedOut:
    """体調の記録を受け付ける(FR-001〜006)。

    同じ送信の再送は保存せず、先の記録を 200 で返す(FR-019)。画面は再送でも
    「おくりました」を出せる。
    """
    result = health_checks.create_health_check(db, resident, body)
    if not result.created:
        response.status_code = 200
    return HealthCheckCreatedOut(id=result.check.id, has_negative=result.check.has_negative)


@router.post("/wishes", status_code=201)
def create_wish(
    body: WishCreate, resident: CurrentResident, db: Db, response: Response
) -> WishCreatedOut:
    """要望を受け付ける(FR-007)。

    同じ送信の再送は保存せず、先の要望を 200 で返す(FR-019)。画面はどちらでも
    「職員さんに伝えました」を出せる。
    """
    wish, created = wishes.create_wish(db, resident, body)
    if not created:
        response.status_code = 200
    return WishCreatedOut(id=wish.id)
