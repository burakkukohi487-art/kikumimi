"""利用者の体調の記録(005 US1、US4)。"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import jst
from app.models import HealthCheck


def checked_today(db: Session, resident_id: str) -> bool:
    """利用者が、日本時間の今日のうちに体調を記録したかを返す(FR-005)。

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
