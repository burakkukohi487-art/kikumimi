"""日本時間の日付の区切り(005 research R6)。

「今日の記録があるか」(005 の FR-005、FR-016)は、施設のある日本の日付で数える。
"""

from datetime import datetime, timedelta

from app import clock

# zoneinfo の Asia/Tokyo は使わない。slim のコンテナには tzdata がないことがあり、
# 日本には夏時間がないので、固定の差で正しく求められるため
JST_OFFSET = timedelta(hours=9)


def today_start_utc() -> datetime:
    """日本時間の今日の0時を、UTC で返す。

    Returns:
        タイムゾーンなしの UTC の日時。DB の `created_at` とそのまま比べられる。
    """
    now_jst = clock.utcnow() + JST_OFFSET
    midnight_jst = now_jst.replace(hour=0, minute=0, second=0, microsecond=0)
    return midnight_jst - JST_OFFSET
