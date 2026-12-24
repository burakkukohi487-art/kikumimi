"""返事の生成と保存を、画面の接続から切り離して行う(specs/002-ai-chat の C4)。

返事は要求ごとに作る別のスレッド(生成スレッド)で作り、できた部分をキューに流す。HTTP の
応答はキューを読んで NDJSON にするだけにする。画面が閉じられたり通信が切れたりしても、
返事を最後まで作って保存し、再読み込みした画面や管理者が全文を見られるようにするためである。

FastAPI の `yield` の依存(get_db)はストリーミングの本文を送る前に終わるので、生成スレッドは
自分で短い DB の Session を開く。
"""

import logging
import queue
import threading
from collections.abc import Callable, Iterator
from datetime import datetime
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app import clock
from app.chat import slots
from app.chat.llm import ChatTurn, LlmUnavailable, get_chat_model
from app.db import SessionLocal
from app.models import Conversation, ConversationMessage
from app.services.conversations import next_seq

logger = logging.getLogger(__name__)

Event = dict[str, Any]

# 生成スレッドが開く Session を作る関数。試験で試験用の DB に差し替えるため、モジュールの
# 変数にしておく
session_factory: Callable[[], Session] = SessionLocal

# キューの終わりの印
_END = object()


def start_generation(
    conversation_id: str,
    content: str,
    received_at: datetime,
    messages: list[ChatTurn],
) -> Iterator[Event]:
    """生成スレッドを起動し、返事のイベントを順に返すイテレーターを返す。

    呼ぶ前に、会話に返事を作る印(generating_since)を付けておく。印は生成スレッドが
    終わるときに必ず外す。

    Args:
        conversation_id: 会話の ID。
        content: 利用者のメッセージ(正規化済み)。
        received_at: メッセージを受け取った時刻。利用者のメッセージの日時にする。
        messages: 推論に渡すシステムプロンプト、履歴、今回の発言。

    Returns:
        `delta`、`done`、`error` のイベントを順に返すイテレーター。
    """
    events: queue.Queue[object] = queue.Queue()
    thread = threading.Thread(
        target=_generate,
        args=(events, conversation_id, content, received_at, messages),
        name=f"generation-{conversation_id}",
        # backend の停止を、返事を作っている途中のスレッドが妨げないようにする
        daemon=True,
    )
    thread.start()

    def read() -> Iterator[Event]:
        while True:
            item = events.get()
            if item is _END:
                return
            yield item  # type: ignore[misc]

    return read()


def _generate(
    events: queue.Queue[object],
    conversation_id: str,
    content: str,
    received_at: datetime,
    messages: list[ChatTurn],
) -> None:
    """生成スレッドの本体。推論を呼び、返事を保存し、印を外す。

    キューを読む人がいなくなっても(画面が閉じられても)、最後まで進める。
    """
    parts: list[str] = []
    saved = False
    try:
        slot = slots.acquire(lambda: events.put({"type": "waiting"}))
        if slot is None:
            # 待っても枠が空かなかった。何も保存せず、時間をおいて話しかけてもらう(FR-021)
            events.put({"type": "error", "code": "busy", "partial": False})
            return
        failed = False
        try:
            for text in get_chat_model().stream(messages):
                parts.append(text)
                events.put({"type": "delta", "text": text})
        except LlmUnavailable as exc:
            # 会話の本文はログに書かない(FR-024)
            logger.warning("推論に失敗しました: %s", exc)
            failed = True
        finally:
            slot.release()
        reply = "".join(parts).strip()
        if not reply:
            # 1文字も返事がない場合は何も保存しない。送ったメッセージを画面の入力欄に戻し、
            # 送り直してもらうため(FR-022)
            events.put({"type": "error", "code": "llm_unavailable", "partial": False})
            return
        saved = _save(conversation_id, content, received_at, reply, interrupted=failed)
        if not saved:
            events.put({"type": "error", "code": "conversation_gone", "partial": False})
        elif failed:
            events.put({"type": "error", "code": "llm_unavailable", "partial": True})
        else:
            events.put({"type": "done"})
    except Exception:
        logger.exception("返事の生成で想定外のエラーが起きました")
        events.put({"type": "error", "code": "llm_unavailable", "partial": saved})
    finally:
        if not saved:
            _release(conversation_id)
        events.put(_END)


def _save(
    conversation_id: str,
    content: str,
    received_at: datetime,
    reply: str,
    *,
    interrupted: bool,
) -> bool:
    """利用者のメッセージと返事を同じトランザクションで保存し、印を外す。

    会話の行をロックして存在を確かめる。返事を作っている間に利用者の登録が解除されると
    会話ごと消えているので、そのときは何も保存しない。

    Returns:
        保存したら True。会話がなくなっていたら False。
    """
    with session_factory() as db:
        conversation = db.scalar(
            select(Conversation).where(Conversation.id == conversation_id).with_for_update()
        )
        if conversation is None:
            db.rollback()
            return False
        now = clock.utcnow()
        seq = next_seq(db, conversation_id)
        db.add_all(
            [
                ConversationMessage(
                    conversation_id=conversation_id,
                    seq=seq,
                    role="resident",
                    kind="message",
                    content=content,
                    created_at=received_at,
                ),
                ConversationMessage(
                    conversation_id=conversation_id,
                    seq=seq + 1,
                    role="ai",
                    kind="message",
                    content=reply,
                    interrupted=interrupted,
                    created_at=now,
                ),
            ]
        )
        conversation.last_activity_at = now
        conversation.generating_since = None
        db.commit()
        return True


def _release(conversation_id: str) -> None:
    """返事を作る印を外す。何も保存しなかったときに呼ぶ。"""
    try:
        with session_factory() as db:
            db.execute(
                update(Conversation)
                .where(Conversation.id == conversation_id)
                .values(generating_since=None)
            )
            db.commit()
    except Exception:
        # 外せなくても、印は GENERATION_STALE_AFTER の後に取り直せる
        logger.exception("返事を作る印を外せませんでした")
