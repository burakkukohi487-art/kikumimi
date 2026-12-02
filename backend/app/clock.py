"""現在時刻の取得。

期限(ログインの7日、管理者用コードの30分、端末の有効期間)を、試験で実時間を待たずに
確かめられるよう、時刻はすべてこのモジュールから取得する。`datetime.now()` を直接呼ばない。
"""

from datetime import UTC, datetime

_override: datetime | None = None


def utcnow() -> datetime:
    """UTC の現在時刻を返す。

    DB の `DATETIME` はタイムゾーンを持たないので、タイムゾーンなしの UTC にそろえる。
    マイクロ秒は切り捨てる。MySQL の `DATETIME` は小数秒を四捨五入して保存するため、
    そのままだと保存した値が最大1秒先へずれ、期限の判定が食い違うからである。

    Returns:
        タイムゾーンなしの UTC の現在時刻(秒単位)。
    """
    if _override is not None:
        return _override
    return datetime.now(UTC).replace(tzinfo=None, microsecond=0)


def set_override(value: datetime | None) -> None:
    """現在時刻を固定する。試験専用。

    Args:
        value: 固定する時刻(タイムゾーンなしの UTC)。None で固定を解除する。
    """
    global _override
    _override = value.replace(microsecond=0) if value is not None else None
