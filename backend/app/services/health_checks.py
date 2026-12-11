"""体調の記録(005 US1)。"""

from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import errors, jst
from app.errors import ApiError
from app.models import HealthCheck, HealthQuestionSet, Resident
from app.schemas import HealthCheckCreate


@dataclass
class Submitted:
    """記録の受け付けの結果。

    Attributes:
        check: 保存した記録、または先に保存されていた記録。
        created: 今回保存したなら True。同じ送信の再送なら False。ルーターが 201 と 200 を
            出し分けるために使う(contracts/api.md)。
    """

    check: HealthCheck
    created: bool


def _find_submitted(db: Session, resident_id: str, submission_id: str) -> HealthCheck | None:
    """同じ利用者の同じ送信で、先に保存された記録を探す。

    Args:
        db: DB の Session。
        resident_id: 利用者の ID。
        submission_id: 送信の ID。

    Returns:
        先に保存された記録。なければ None。
    """
    return db.scalar(
        select(HealthCheck).where(
            HealthCheck.resident_id == resident_id,
            HealthCheck.submission_id == submission_id,
        )
    )


def create_health_check(db: Session, resident: Resident, body: HealthCheckCreate) -> Submitted:
    """体調の記録を受け付ける(FR-001〜006、FR-019、FR-031)。

    処理の順は data-model.md の「体調の記録を受け付ける」のとおり。

    Args:
        db: DB の Session。
        resident: 端末に結びついた利用者。
        body: 入力。

    Returns:
        保存した記録と、今回保存したかどうか。

    Raises:
        ApiError: 422 `validation_error`(版が利用者のグループのものでない、または答えの
            数や番号が質問と合わない)。
    """
    submission_id = str(body.submission_id)
    found = _find_submitted(db, resident.id, submission_id)
    if found is not None:
        # 本文が最初の送信と違っても、最初の内容を返す。再送で中身を変えさせない
        return Submitted(found, created=False)

    # 他のグループの版は、存在しない版と同じ扱いにする。今の版でなくてもよいのは、
    # 答えている途中に質問が変わっても、利用者が見ていた質問で保存するためである
    question_set = db.scalar(
        select(HealthQuestionSet).where(
            HealthQuestionSet.id == body.question_set_id,
            HealthQuestionSet.group_id == resident.group_id,
        )
    )
    if question_set is None or len(body.answers) != len(question_set.questions):
        raise ApiError(422, errors.VALIDATION_ERROR)

    answers = []
    for question, index in zip(question_set.questions, body.answers, strict=True):
        choices = question["choices"]
        if not 0 <= index < len(choices):
            raise ApiError(422, errors.VALIDATION_ERROR)
        choice = choices[index]
        # 言葉を写して残し、後で質問を変えても記録の表示が変わらないようにする(FR-031)
        answers.append(
            {"question": question["text"], "answer": choice["text"], "negative": choice["negative"]}
        )

    check = HealthCheck(
        group_id=resident.group_id,
        resident_id=resident.id,
        submission_id=submission_id,
        question_set_id=question_set.id,
        answers=answers,
        has_negative=any(a["negative"] for a in answers),
        note=body.note,
    )
    db.add(check)
    try:
        db.commit()
    except IntegrityError:
        # 先の確認の後に、同じ送信が別の接続で保存された。UNIQUE の違反は、先の保存が
        # 確定してから返るので、取り直せば必ず見つかる
        db.rollback()
        found = _find_submitted(db, resident.id, submission_id)
        if found is None:
            raise
        return Submitted(found, created=False)
    return Submitted(check, created=True)


def checked_today(db: Session, resident_id: str) -> bool:
    """利用者が今日(日本時間)の体調を記録したかを返す(FR-005、research R6)。

    Args:
        db: DB の Session。
        resident_id: 利用者の ID。

    Returns:
        日本時間の今日の0時以降の記録があれば True。
    """
    found = db.scalar(
        select(HealthCheck.id)
        .where(
            HealthCheck.resident_id == resident_id,
            HealthCheck.created_at >= jst.today_start_utc(),
        )
        .limit(1)
    )
    return found is not None
