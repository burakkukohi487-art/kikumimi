"""日本時間の日付の区切り(005 research R6)。"""

from datetime import datetime

import pytest

from app import jst
from tests.conftest import FrozenClock


@pytest.mark.parametrize(
    ("now_utc", "expected"),
    [
        # 日本時間の 12/10 0:00 ちょうど(UTC では前日の 15:00)からが 12/10
        (datetime(2026, 12, 9, 15, 0, 0), datetime(2026, 12, 9, 15, 0, 0)),
        # 日本時間の 12/9 23:59:59 はまだ 12/9
        (datetime(2026, 12, 9, 14, 59, 59), datetime(2026, 12, 8, 15, 0, 0)),
        # UTC の日付が変わっても、日本時間ではまだ同じ日の朝
        (datetime(2026, 12, 10, 0, 30, 0), datetime(2026, 12, 9, 15, 0, 0)),
    ],
)
def test_today_start_is_japan_midnight_in_utc(
    frozen_clock: FrozenClock, now_utc: datetime, expected: datetime
) -> None:
    frozen_clock.set(now_utc)
    assert jst.today_start_utc() == expected
