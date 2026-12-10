"""利用者の登録解除(US3/AC5、FR-047)。"""

from collections.abc import Callable

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import (
    CareGroup,
    Conversation,
    ConversationMessage,
    Device,
    NameRequest,
    Resident,
)
from tests.conftest import Factory, RecordingFakeModel


@pytest.fixture
def group(factory: Factory) -> CareGroup:
    return factory.group(factory.admin())


def remove(client: TestClient, group: CareGroup, resident_id: str):
    return client.delete(f"/api/groups/{group.id}/residents/{resident_id}")


def count(db: Session, model: type) -> int:
    return db.scalar(select(func.count()).select_from(model))


class TestRemoveResident:
    def test_member_removes_resident_and_device_returns_to_entry(
        self, factory: Factory, new_client: Callable[[], TestClient], group: CareGroup, db: Session
    ) -> None:
        member = factory.admin()
        factory.membership(group, member, "member")
        admin = factory.login(new_client(), member)
        resident = factory.resident(group, "たろう")
        device = factory.use_device(new_client(), factory.device(group, resident))

        assert remove(admin, group, resident.id).status_code == 204
        assert admin.get(f"/api/groups/{group.id}/residents").json() == []
        # 端末の記録は残り、同じ入口の入力画面に戻る
        state = device.get("/api/device").json()
        entry_token = factory.entry(group).entry_token
        assert state == {"state": "unregistered", "entry_token": entry_token}
        assert count(db, Device) == 1

    def test_pending_and_rejected_devices_return_to_entry(
        self, factory: Factory, new_client: Callable[[], TestClient], group: CareGroup, db: Session
    ) -> None:
        resident = factory.resident(group, "たろう")
        pending = factory.device(group)
        rejected = factory.device(group)
        factory.name_request(group, resident, pending)
        factory.name_request(group, resident, rejected, status="rejected")
        member = factory.admin()
        factory.membership(group, member, "member")
        admin = factory.login(new_client(), member)

        assert remove(admin, group, resident.id).status_code == 204
        assert count(db, NameRequest) == 0
        for info in (pending, rejected):
            state = factory.use_device(new_client(), info).get("/api/device").json()
            assert state["state"] == "unregistered"

    def test_same_name_can_be_registered_again(
        self, factory: Factory, new_client: Callable[[], TestClient], group: CareGroup
    ) -> None:
        member = factory.admin()
        factory.membership(group, member, "member")
        admin = factory.login(new_client(), member)
        resident = factory.resident(group, "たろう")
        remove(admin, group, resident.id)

        entry = factory.entry(group)
        response = new_client().post(
            f"/api/entries/{entry.entry_token}/resident",
            json={"name": "たろう", "code": entry.code},
        )
        # 同名の申請ではなく、新しい利用者として登録される
        assert response.status_code == 201

    def test_conversations_are_removed_with_resident(
        self,
        factory: Factory,
        new_client: Callable[[], TestClient],
        group: CareGroup,
        db: Session,
        fake_llm: RecordingFakeModel,
    ) -> None:
        # 会話の記録も消え、他の利用者の会話は残る(002 の FR-027)
        member = factory.admin()
        factory.membership(group, member, "member")
        admin = factory.login(new_client(), member)
        clients = {}
        for name in ("たろう", "はなこ"):
            resident = factory.resident(group, name)
            client = factory.use_device(new_client(), factory.device(group, resident))
            client.post("/api/chat/conversation")
            client.post("/api/chat/conversation/messages", json={"content": "こんにちは"})
            clients[name] = resident

        assert remove(admin, group, clients["たろう"].id).status_code == 204

        assert db.scalars(select(Conversation.resident_id)).all() == [clients["はなこ"].id]
        assert count(db, ConversationMessage) == 3

    def test_other_group_resident_looks_missing(
        self, factory: Factory, new_client: Callable[[], TestClient], group: CareGroup, db: Session
    ) -> None:
        outsider = factory.admin()
        other = factory.group(outsider, name="よそのグループ")
        client = factory.login(new_client(), outsider)
        resident = factory.resident(group, "たろう")

        missing = "00000000-0000-4000-8000-000000000000"
        for resident_id in (resident.id, missing):
            response = remove(client, other, resident_id)
            assert response.status_code == 404
            assert response.json() == {"error": {"code": "not_found"}}
        assert count(db, Resident) == 1
