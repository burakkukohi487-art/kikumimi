"""メッセージの送信と返事のストリーム(002 の US1、FR-002〜FR-004、FR-022、C3、C4、C7)。"""

import threading
from collections.abc import Callable

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Conversation, ConversationMessage
from tests.conftest import (
    Factory,
    RecordingFakeModel,
    chat_events,
    resident_client,
    wait_generations,
)

BASE = "/api/chat/conversation"


@pytest.fixture
def chat(
    factory: Factory, new_client: Callable[[], TestClient], fake_llm: RecordingFakeModel
) -> TestClient:
    client, _, _ = resident_client(factory, new_client)
    client.post(BASE)
    return client


def send(client: TestClient, content: str):
    return client.post(f"{BASE}/messages", json={"content": content})


def saved_messages(db: Session) -> list[ConversationMessage]:
    db.expire_all()
    return list(
        db.scalars(
            select(ConversationMessage)
            .where(ConversationMessage.kind == "message")
            .order_by(ConversationMessage.seq)
        )
    )


@pytest.mark.parametrize("content", ["", "   ", "　　", "あ" * 201])
def test_invalid_content_is_rejected(chat: TestClient, content: str) -> None:
    response = send(chat, content)

    assert response.status_code == 422
    assert response.json() == {"error": {"code": "validation_error"}}


def test_content_is_normalized(chat: TestClient, db: Session) -> None:
    # 前後の全角の空白を除き、濁点の分かれた形を合成済みの形にそろえる
    response = send(chat, "　がき" + "い" * 197 + " ")

    assert chat_events(response)[-1] == {"type": "done"}
    assert saved_messages(db)[0].content == "がき" + "い" * 197


def test_stream_events_and_headers(chat: TestClient, db: Session) -> None:
    response = send(chat, "今日は寒いね")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/x-ndjson")
    assert response.headers["cache-control"] == "no-cache, no-transform"
    assert response.headers["x-accel-buffering"] == "no"
    events = chat_events(response)
    assert events[0] == {"type": "accepted"}
    assert events[-1] == {"type": "done"}
    deltas = [e["text"] for e in events[1:-1]]
    assert all(e["type"] == "delta" for e in events[1:-1])
    assert "".join(deltas) == "そうなんですね。もう少し聞かせてくださいね"


def test_message_and_reply_are_saved(chat: TestClient, db: Session) -> None:
    before = db.scalar(select(Conversation))
    send(chat, "今日は寒いね")

    messages = saved_messages(db)
    assert [(m.role, m.content, m.interrupted) for m in messages] == [
        ("resident", "今日は寒いね", False),
        ("ai", "そうなんですね。もう少し聞かせてくださいね", False),
    ]
    assert messages[0].seq + 1 == messages[1].seq
    after = db.scalar(select(Conversation))
    assert after.last_activity_at >= before.last_activity_at
    assert after.generating_since is None


def test_history_is_last_twelve_turns(
    chat: TestClient, fake_llm: RecordingFakeModel
) -> None:
    for i in range(15):
        send(chat, f"はなし{i}")

    messages = fake_llm.calls[-1]
    assert messages[0]["role"] == "system"
    assert "たろう" in messages[0]["content"]
    history = messages[1:-1]
    # あいさつを含めず、直近12往復だけを渡す(C7)
    assert len(history) == 24
    assert history[0] == {"role": "user", "content": "はなし2"}
    assert history[-2] == {"role": "user", "content": "はなし13"}
    assert history[-1]["role"] == "assistant"
    assert messages[-1] == {"role": "user", "content": "はなし14"}


def test_failure_without_reply_saves_nothing(
    chat: TestClient, db: Session, fake_llm: RecordingFakeModel
) -> None:
    fake_llm.fail_after = 0

    events = chat_events(send(chat, "こんにちは"))

    assert events[-1] == {"type": "error", "code": "llm_unavailable", "partial": False}
    assert saved_messages(db) == []
    db.expire_all()
    assert db.scalar(select(Conversation)).generating_since is None


def test_failure_midway_saves_partial_reply(
    chat: TestClient, db: Session, fake_llm: RecordingFakeModel
) -> None:
    fake_llm.fail_after = 5

    events = chat_events(send(chat, "こんにちは"))

    assert events[-1] == {"type": "error", "code": "llm_unavailable", "partial": True}
    messages = saved_messages(db)
    assert [(m.role, m.interrupted) for m in messages] == [("resident", False), ("ai", True)]
    # fake は1文字ずつ返すので、5文字まで届いたところで切れる
    assert messages[1].content == "そうなんで"


def test_resident_removed_while_generating(
    factory: Factory,
    new_client: Callable[[], TestClient],
    db: Session,
    fake_llm: RecordingFakeModel,
) -> None:
    client, resident, group = resident_client(factory, new_client)
    client.post(BASE)
    fake_llm.gate = threading.Event()

    result: dict = {}
    sender = threading.Thread(target=lambda: result.update(r=send(client, "こんにちは")))
    sender.start()
    assert fake_llm.started.acquire(timeout=5)
    # 返事を作っている間に、管理者が利用者の登録を解除する
    admin = factory.admin()
    factory.membership(group, admin, "member")
    staff = factory.login(new_client(), admin)
    assert staff.delete(f"/api/groups/{group.id}/residents/{resident.id}").status_code == 204
    fake_llm.gate.set()
    sender.join(10)

    assert chat_events(result["r"])[-1] == {
        "type": "error",
        "code": "conversation_gone",
        "partial": False,
    }
    assert saved_messages(db) == []


def test_generation_finishes_when_client_disconnects(
    chat: TestClient, db: Session, fake_llm: RecordingFakeModel
) -> None:
    fake_llm.gate = threading.Event()

    # ストリームを1行だけ読んで閉じる。画面を閉じた場合と同じ。返事はまだ作っていない
    with chat.stream("POST", f"{BASE}/messages", json={"content": "こんにちは"}) as response:
        first = next(response.iter_lines())
        assert first == '{"type": "accepted"}'
        assert fake_llm.started.acquire(timeout=5)
        fake_llm.gate.set()
    wait_generations()

    assert len(saved_messages(db)) == 2
