"""グループの毎日の質問(005 research R2)。"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import HealthQuestionSet

# グループを作ったときの質問(005 FR-002)。マイナスの答えは「つらい」「眠れなかった」「ない」
# (005 FR-006)。alembic/versions/0002_health_and_wishes.py にも同じ内容を書いてある
DEFAULT_QUESTIONS = [
    {
        "text": "体の調子",
        "choices": [
            {"text": "げんき", "negative": False},
            {"text": "ふつう", "negative": False},
            {"text": "つらい", "negative": True},
        ],
    },
    {
        "text": "よく眠れましたか",
        "choices": [
            {"text": "よく眠れた", "negative": False},
            {"text": "ふつう", "negative": False},
            {"text": "眠れなかった", "negative": True},
        ],
    },
    {
        "text": "食欲はありますか",
        "choices": [
            {"text": "ある", "negative": False},
            {"text": "ふつう", "negative": False},
            {"text": "ない", "negative": True},
        ],
    },
]


def create_default_set(db: Session, group_id: str) -> HealthQuestionSet:
    """既定の質問を版1として追加する。commit はしない。

    グループの作成と同じトランザクションで呼び、質問のないグループができないようにする。

    Args:
        db: DB の Session。
        group_id: 作成したグループの ID。

    Returns:
        追加した版。
    """
    question_set = HealthQuestionSet(group_id=group_id, version=1, questions=DEFAULT_QUESTIONS)
    db.add(question_set)
    return question_set


def current_set(db: Session, group_id: str) -> HealthQuestionSet:
    """グループの今の質問(版の番号が最大の行)を返す。

    Args:
        db: DB の Session。
        group_id: グループの ID。

    Returns:
        今の版。グループの作成とマイグレーションで版1を必ず作るので、常に存在する。
    """
    return db.scalars(
        select(HealthQuestionSet)
        .where(HealthQuestionSet.group_id == group_id)
        .order_by(HealthQuestionSet.version.desc())
        .limit(1)
    ).one()
