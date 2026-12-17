"""同時に返事を作る数(推論の枠)を数える(specs/002-ai-chat の C5)。

Ollama も並列数を超えた要求を内部で待たせるが、待っていることを backend から知る方法がない。
backend で数えれば、待っていることを利用者に伝えられ(FR-021)、待つ時間の上限も決められる。

backend は uvicorn の1プロセスで動かす前提で、プロセス内のセマフォで全体を数える。
backend を複数プロセスにする場合は、この数え方を見直す必要がある。
"""

import threading
from collections.abc import Callable

from app.config import get_settings

# 枠が空くのを待つ上限(秒)。これを超えたら、時間をおいて話しかけるよう案内する(FR-021)。
# 試験で短くするため、モジュールの変数にしておく
WAIT_LIMIT_SECONDS = 30.0

_lock = threading.Lock()
_semaphore: threading.BoundedSemaphore | None = None
_size = 0


def _current() -> threading.BoundedSemaphore:
    """設定の枠の数のセマフォを返す。枠の数が変わっていれば作り直す(試験のため)。"""
    global _semaphore, _size
    size = get_settings().llm_max_parallel
    with _lock:
        if _semaphore is None or _size != size:
            _semaphore = threading.BoundedSemaphore(size)
            _size = size
        return _semaphore


class Slot:
    """取った推論の枠。`release` で返す。"""

    def __init__(self, semaphore: threading.BoundedSemaphore) -> None:
        """作る。

        Args:
            semaphore: 枠を取ったセマフォ。返すときに同じものへ返す。
        """
        self._semaphore = semaphore

    def release(self) -> None:
        """枠を返す。"""
        self._semaphore.release()


def acquire(on_wait: Callable[[], None]) -> Slot | None:
    """推論の枠を取る。

    すぐに取れなければ `on_wait` を1回呼んでから、最大 `WAIT_LIMIT_SECONDS` 秒待つ。

    Args:
        on_wait: 枠が空くのを待ち始めるときに呼ぶ。利用者に待つよう案内するため。

    Returns:
        取った枠。待っても取れなければ None。
    """
    semaphore = _current()
    if semaphore.acquire(blocking=False):
        return Slot(semaphore)
    on_wait()
    if semaphore.acquire(timeout=WAIT_LIMIT_SECONDS):
        return Slot(semaphore)
    return None
