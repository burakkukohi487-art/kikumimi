"""同時の送信(002 の US3、FR-019〜FR-021、SC-008、C5、C6)。

返事を作っている状態は、fake の `gate` で止めて作る。時間に頼った待ち合わせはしない。
"""

import threading
from collections.abc import Callable

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.chat import slots
from app.models import Conversation, ConversationMessage
from tests.conftest import (
    Factory,
    FrozenClock,
    RecordingFakeModel,
    chat_events,
    resident_client,
)

BASE = "/api/chat/conversation"


def send_in_background(client: TestClient, content: str = "こんにちは"):
    result: dict = {}
    thread = threading.Thread(
        target=lambda: result.update(
            response=client.post(f"{BASE}/messages", json={"content": content})
        )
    )
    thread.start()
    return thread, result


@pytest.fixture
def gated(fake_llm: RecordingFakeModel) -> RecordingFakeModel:
    fake_llm.gate = threading.Event()
    return fake_llm


def test_second_request_from_same_device_is_rejected(
    factory: Factory, new_client: Callable[[], TestClient], gated: RecordingFakeModel
) -> None:
    client, _, _ = resident_client(factory, new_client)
    client.post(BASE)
    thread, result = send_in_background(client)
    assert gated.started.acquire(timeout=5)

    second = client.post(f"{BASE}/messages", json={"content": "もうひとつ"})
    end = client.post(f"{BASE}/end")
    gated.gate.set()
    thread.join(10)

    # 2つとも受け付けられることはない(SC-008)
    assert second.status_code == 409
    assert second.json() == {"error": {"code": "reply_in_progress"}}
    assert end.status_code == 409
    assert end.json() == {"error": {"code": "reply_in_progress"}}
    assert chat_events(result["response"])[-1] == {"type": "done"}


def test_stale_generation_mark_can_be_taken_again(
    factory: Factory,
    new_client: Callable[[], TestClient],
    db: Session,
    frozen_clock: FrozenClock,
    fake_llm: RecordingFakeModel,
) -> None:
    client, _, _ = resident_client(factory, new_client)
    conversation_id = client.post(BASE).json()["id"]
    # backend が返事の途中で止まり、印を外し忘れた状態
    db.execute(
        update(Conversation)
        .where(Conversation.id == conversation_id)
        .values(generating_since=frozen_clock.now)
    )
    db.commit()

    frozen_clock.advance(seconds=119)
    assert client.post(f"{BASE}/messages", json={"content": "a"}).status_code == 409

    frozen_clock.advance(seconds=2)
    response = client.post(f"{BASE}/messages", json={"content": "a"})
    assert chat_events(response)[-1] == {"type": "done"}


def test_three_residents_are_not_kept_waiting(
    factory: Factory, new_client: Callable[[], TestClient], gated: RecordingFakeModel
) -> None:
    clients = []
    for name in ("たろう", "はなこ", "じろう"):
        client, _, _ = resident_client(factory, new_client, name=name)
        client.post(BASE)
        clients.append(client)

    sent = [send_in_background(c) for c in clients]
    for _ in clients:
        assert gated.started.acquire(timeout=5)
    gated.gate.set()
    for thread, _ in sent:
        thread.join(10)

    for _, result in sent:
        events = chat_events(result["response"])
        # 3人とも待ちの案内なしに返事を受け取る(FR-020)
        assert {"type": "waiting"} not in events
        assert events[-1] == {"type": "done"}


def test_fourth_resident_waits_for_a_slot(
    factory: Factory, new_client: Callable[[], TestClient], gated: RecordingFakeModel
) -> None:
    clients = []
    for name in ("たろう", "はなこ", "じろう", "しろう"):
        client, _, _ = resident_client(factory, new_client, name=name)
        client.post(BASE)
        clients.append(client)

    first_three = [send_in_background(c) for c in clients[:3]]
    for _ in range(3):
        assert gated.started.acquire(timeout=5)
    fourth_thread, fourth = send_in_background(clients[3])
    # 4人目が枠を待ち始めてから、先の返事を進める
    assert not gated.started.acquire(timeout=0.5)
    gated.gate.set()
    for thread, _ in [*first_three, (fourth_thread, fourth)]:
        thread.join(10)

    events = chat_events(fourth["response"])
    # 待つよう案内した後に、順番が来て返事が届く(FR-021)
    assert events[:2] == [{"type": "accepted"}, {"type": "waiting"}]
    assert events[-1] == {"type": "done"}


def test_busy_when_no_slot_becomes_free(
    factory: Factory,
    new_client: Callable[[], TestClient],
    db: Session,
    gated: RecordingFakeModel,
    settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings.llm_max_parallel = 1
    monkeypatch.setattr(slots, "WAIT_LIMIT_SECONDS", 0.2)
    first, _, _ = resident_client(factory, new_client, name="たろう")
    second, _, _ = resident_client(factory, new_client, name="はなこ")
    first.post(BASE)
    second_id = second.post(BASE).json()["id"]
    thread, result = send_in_background(first)
    assert gated.started.acquire(timeout=5)

    response = second.post(f"{BASE}/messages", json={"content": "こんにちは"})
    gated.gate.set()
    thread.join(10)

    events = chat_events(response)
    assert events == [
        {"type": "accepted"},
        {"type": "waiting"},
        {"type": "error", "code": "busy", "partial": False},
    ]
    # 何も保存せず、印も外す
    db.expire_all()
    saved = db.scalars(
        select(ConversationMessage).where(
            ConversationMessage.conversation_id == second_id,
            ConversationMessage.kind == "message",
        )
    ).all()
    assert saved == []
    assert db.get(Conversation, second_id).generating_since is None
    assert chat_events(result["response"])[-1] == {"type": "done"}
