"""会話の開始、終了、無操作の終了(002 の US1、FR-001、FR-005〜FR-007、FR-025)。"""

from collections.abc import Callable
from datetime import timedelta

from fastapi.testclient import TestClient
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.chat.prompts import FAREWELL
from app.models import Conversation, ConversationMessage
from tests.conftest import (
    Factory,
    FrozenClock,
    RecordingFakeModel,
    chat_events,
    resident_client,
)

BASE = "/api/chat/conversation"


def test_start_creates_greeting_with_name(
    factory: Factory, new_client: Callable[[], TestClient], db: Session
) -> None:
    client, resident, _ = resident_client(factory, new_client)

    response = client.post(BASE)

    assert response.status_code == 201
    body = response.json()
    assert body["generating"] is False
    assert len(body["messages"]) == 1
    greeting = body["messages"][0]
    assert greeting["role"] == "ai"
    assert greeting["kind"] == "greeting"
    assert "たろうさん" in greeting["content"]
    conversation = db.get(Conversation, body["id"])
    assert conversation.resident_id == resident.id
    assert conversation.open_resident_id == resident.id


def test_start_returns_open_conversation(
    factory: Factory, new_client: Callable[[], TestClient], db: Session
) -> None:
    client, _, _ = resident_client(factory, new_client)
    first = client.post(BASE).json()

    again = client.post(BASE)

    assert again.status_code == 200
    assert again.json()["id"] == first["id"]
    assert db.scalar(select(Conversation.id).where(Conversation.id != first["id"])) is None


def test_get_returns_only_open_conversation(
    factory: Factory, new_client: Callable[[], TestClient]
) -> None:
    client, _, _ = resident_client(factory, new_client)
    assert client.get(BASE).json() == {"conversation": None}

    started = client.post(BASE).json()
    assert client.get(BASE).json()["conversation"]["id"] == started["id"]

    client.post(f"{BASE}/end")
    # 終わった会話は利用者に見せない(FR-025)
    assert client.get(BASE).json() == {"conversation": None}


def test_end_saves_farewell(
    factory: Factory, new_client: Callable[[], TestClient], db: Session
) -> None:
    client, _, _ = resident_client(factory, new_client)
    conversation_id = client.post(BASE).json()["id"]

    response = client.post(f"{BASE}/end")

    assert response.status_code == 200
    farewell = response.json()["farewell"]
    assert farewell["kind"] == "farewell"
    assert farewell["content"] == FAREWELL
    conversation = db.get(Conversation, conversation_id)
    assert conversation.end_reason == "resident"
    assert conversation.ended_at is not None
    assert conversation.open_resident_id is None


def test_end_without_conversation(
    factory: Factory, new_client: Callable[[], TestClient]
) -> None:
    client, _, _ = resident_client(factory, new_client)

    response = client.post(f"{BASE}/end")

    assert response.status_code == 409
    assert response.json() == {"error": {"code": "no_conversation"}}


def test_idle_conversation_ends_after_ten_minutes(
    factory: Factory,
    new_client: Callable[[], TestClient],
    db: Session,
    frozen_clock: FrozenClock,
    fake_llm: RecordingFakeModel,
) -> None:
    client, _, _ = resident_client(factory, new_client)
    conversation_id = client.post(BASE).json()["id"]
    client.post(f"{BASE}/messages", json={"content": "こんにちは"})
    last_activity = db.get(Conversation, conversation_id).last_activity_at

    frozen_clock.advance(minutes=9, seconds=59)
    assert client.get(BASE).json()["conversation"] is not None

    frozen_clock.advance(seconds=1)
    assert client.get(BASE).json() == {"conversation": None}

    db.expire_all()
    conversation = db.get(Conversation, conversation_id)
    assert conversation.end_reason == "idle"
    # 判定した時刻ではなく、最後のメッセージから10分の時刻で終える(C8)
    assert conversation.ended_at == last_activity + timedelta(minutes=10)
    assert conversation.open_resident_id is None


def test_send_after_idle_is_no_conversation(
    factory: Factory, new_client: Callable[[], TestClient], frozen_clock: FrozenClock
) -> None:
    client, _, _ = resident_client(factory, new_client)
    client.post(BASE)
    frozen_clock.advance(minutes=11)

    response = client.post(f"{BASE}/messages", json={"content": "こんにちは"})

    assert response.status_code == 409
    assert response.json() == {"error": {"code": "no_conversation"}}


def test_start_after_idle_creates_new_conversation(
    factory: Factory, new_client: Callable[[], TestClient], frozen_clock: FrozenClock
) -> None:
    client, _, _ = resident_client(factory, new_client)
    first = client.post(BASE).json()["id"]
    frozen_clock.advance(minutes=11)

    second = client.post(BASE)

    assert second.status_code == 201
    assert second.json()["id"] != first


def test_generating_conversation_does_not_end(
    factory: Factory,
    new_client: Callable[[], TestClient],
    db: Session,
    frozen_clock: FrozenClock,
) -> None:
    client, _, _ = resident_client(factory, new_client)
    conversation_id = client.post(BASE).json()["id"]
    frozen_clock.advance(minutes=9)
    # 返事を作っている印を付けた状態を直接作る
    db.execute(
        update(Conversation)
        .where(Conversation.id == conversation_id)
        .values(generating_since=frozen_clock.now)
    )
    db.commit()
    # 最後のメッセージから10分を過ぎても、印が新しい(120秒未満)うちは終えない
    frozen_clock.advance(seconds=90)

    body = client.get(BASE).json()

    assert body["conversation"]["id"] == conversation_id
    assert body["conversation"]["generating"] is True


def test_end_while_generating_is_rejected(
    factory: Factory,
    new_client: Callable[[], TestClient],
    db: Session,
    frozen_clock: FrozenClock,
) -> None:
    client, _, _ = resident_client(factory, new_client)
    conversation_id = client.post(BASE).json()["id"]
    db.execute(
        update(Conversation)
        .where(Conversation.id == conversation_id)
        .values(generating_since=frozen_clock.now)
    )
    db.commit()

    response = client.post(f"{BASE}/end")

    assert response.status_code == 409
    assert response.json() == {"error": {"code": "reply_in_progress"}}


def test_messages_are_listed_in_order(
    factory: Factory,
    new_client: Callable[[], TestClient],
    db: Session,
    fake_llm: RecordingFakeModel,
) -> None:
    client, _, _ = resident_client(factory, new_client)
    client.post(BASE)
    for text in ("ひとつめ", "ふたつめ"):
        assert chat_events(client.post(f"{BASE}/messages", json={"content": text}))[-1] == {
            "type": "done"
        }

    messages = client.get(BASE).json()["conversation"]["messages"]

    assert [(m["role"], m["kind"]) for m in messages] == [
        ("ai", "greeting"),
        ("resident", "message"),
        ("ai", "message"),
        ("resident", "message"),
        ("ai", "message"),
    ]
    assert [m["content"] for m in messages][1::2] == ["ひとつめ", "ふたつめ"]
    seqs = db.scalars(select(ConversationMessage.seq).order_by(ConversationMessage.seq)).all()
    assert seqs == [1, 2, 3, 4, 5]
