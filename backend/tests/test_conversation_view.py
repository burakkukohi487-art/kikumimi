"""管理者による会話の閲覧(002 の US4、FR-026、FR-029)。"""

from collections.abc import Callable

import pytest
from fastapi.testclient import TestClient

from tests.conftest import Factory, FrozenClock, RecordingFakeModel, resident_client


@pytest.fixture
def scene(
    factory: Factory,
    new_client: Callable[[], TestClient],
    fake_llm: RecordingFakeModel,
    frozen_clock: FrozenClock,
):
    client, resident, group = resident_client(factory, new_client)
    owner = factory.admin()
    factory.membership(group, owner, "owner")
    member = factory.admin()
    factory.membership(group, member, "member")
    return {
        "resident_client": client,
        "resident": resident,
        "group": group,
        "owner": factory.login(new_client(), owner),
        "member": factory.login(new_client(), member),
        "clock": frozen_clock,
        "llm": fake_llm,
    }


def list_path(scene) -> str:
    return f"/api/groups/{scene['group'].id}/residents/{scene['resident'].id}/conversations"


def talk(client: TestClient, *texts: str) -> str:
    conversation_id = client.post("/api/chat/conversation").json()["id"]
    for text in texts:
        client.post("/api/chat/conversation/messages", json={"content": text})
    return conversation_id


def test_empty_list(scene) -> None:
    response = scene["owner"].get(list_path(scene))

    assert response.status_code == 200
    assert response.json() == {
        "resident": {"id": scene["resident"].id, "name": "たろう"},
        "conversations": [],
    }


def test_list_is_newest_first_with_turns_and_end_reason(scene) -> None:
    client = scene["resident_client"]
    first = talk(client, "ひとつめ", "ふたつめ")
    client.post("/api/chat/conversation/end")
    scene["clock"].advance(minutes=1)
    second = talk(client, "みっつめ")
    client.post("/api/chat/conversation/end")
    scene["clock"].advance(minutes=1)
    third = talk(client)
    # 3つめの会話を、無操作の10分で終えるべき状態にする
    scene["clock"].advance(minutes=10)

    for role in ("owner", "member"):
        conversations = scene[role].get(list_path(scene)).json()["conversations"]
        assert [c["id"] for c in conversations] == [third, second, first], role
        by_id = {c["id"]: c for c in conversations}
        assert by_id[first]["turns"] == 2
        assert by_id[first]["end_reason"] == "resident"
        assert by_id[second]["turns"] == 1
        assert by_id[third]["turns"] == 0
        # 一覧を開いた時点で、無操作の会話を終えてから返す
        assert by_id[third]["end_reason"] == "idle"
        assert by_id[third]["ended_at"] is not None


def test_open_conversation_is_listed_as_ongoing(scene) -> None:
    talk(scene["resident_client"], "こんにちは")

    conversation = scene["owner"].get(list_path(scene)).json()["conversations"][0]

    assert conversation["ended_at"] is None
    assert conversation["end_reason"] is None
    assert conversation["turns"] == 1


def test_detail_lists_messages_in_order(scene) -> None:
    scene["llm"].fail_after = 3
    conversation_id = talk(scene["resident_client"], "こんにちは")

    response = scene["member"].get(f"{list_path(scene)}/{conversation_id}")

    assert response.status_code == 200
    body = response.json()
    assert body["id"] == conversation_id
    assert body["resident"] == {"id": scene["resident"].id, "name": "たろう"}
    assert body["ended_at"] is None
    assert body["generating"] is False
    assert [(m["role"], m["kind"], m["interrupted"]) for m in body["messages"]] == [
        ("ai", "greeting", False),
        ("resident", "message", False),
        ("ai", "message", True),
    ]
    assert body["messages"][2]["content"] == "そうな"


def test_conversation_of_another_resident_is_not_found(
    scene, factory: Factory, new_client: Callable[[], TestClient]
) -> None:
    other = factory.resident(scene["group"], "はなこ")
    other_client = factory.use_device(new_client(), factory.device(scene["group"], other))
    other_conversation = talk(other_client)

    # 同じグループでも、パスの利用者の会話でなければ見つからない
    response = scene["owner"].get(f"{list_path(scene)}/{other_conversation}")

    assert response.status_code == 404
    assert response.json() == {"error": {"code": "not_found"}}


def test_other_group_looks_the_same_as_missing(
    scene, factory: Factory, new_client: Callable[[], TestClient]
) -> None:
    conversation_id = talk(scene["resident_client"])
    outsider = factory.admin()
    other_group = factory.group(outsider, name="よそのグループ")
    client = factory.login(new_client(), outsider)
    missing = "00000000-0000-4000-8000-000000000000"
    resident_id = scene["resident"].id

    paths = [
        # 所属していないグループ
        f"/api/groups/{scene['group'].id}/residents/{resident_id}/conversations",
        f"/api/groups/{scene['group'].id}/residents/{resident_id}/conversations/{conversation_id}",
        # 自分のグループに、他のグループの利用者を指定する
        f"/api/groups/{other_group.id}/residents/{resident_id}/conversations",
        f"/api/groups/{other_group.id}/residents/{resident_id}/conversations/{conversation_id}",
        # 存在しない利用者と会話
        f"/api/groups/{other_group.id}/residents/{missing}/conversations",
        f"/api/groups/{other_group.id}/residents/{missing}/conversations/{missing}",
    ]
    for path in paths:
        response = client.get(path)
        assert response.status_code == 404, path
        assert response.json() == {"error": {"code": "not_found"}}, path
