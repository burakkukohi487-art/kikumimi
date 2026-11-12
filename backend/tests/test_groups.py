"""管理グループの作成と表示(US1、US3、FR-007、FR-008、FR-014)。"""

import re

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import GroupEntry, Membership
from tests.conftest import Factory


def create_group(client: TestClient, name: str = "ひだまり"):
    return client.post("/api/groups", json={"name": name})


@pytest.fixture
def owner_client(factory: Factory, client: TestClient) -> TestClient:
    return factory.login(client, factory.admin())


class TestCreateGroup:
    def test_creator_becomes_owner(self, owner_client: TestClient, db: Session) -> None:
        response = create_group(owner_client)
        assert response.status_code == 201
        body = response.json()
        assert body["name"] == "ひだまり"
        assert body["role"] == "owner"

        membership = db.scalar(select(Membership).where(Membership.group_id == body["id"]))
        assert membership.role == "owner"

    @pytest.mark.parametrize(
        ("name", "stored"),
        [("  ひだまり  ", "ひだまり"), ("　ひだまり　", "ひだまり"), ("あ" * 50, "あ" * 50)],
    )
    def test_name_is_trimmed(self, owner_client: TestClient, name: str, stored: str) -> None:
        response = create_group(owner_client, name)
        assert response.status_code == 201
        assert response.json()["name"] == stored

    @pytest.mark.parametrize("name", ["", "   ", "　", "あ" * 51])
    def test_invalid_name_is_rejected(self, owner_client: TestClient, name: str) -> None:
        response = create_group(owner_client, name)
        assert response.status_code == 422
        assert response.json() == {"error": {"code": "validation_error"}}

    def test_entries_are_created_with_the_group(
        self, owner_client: TestClient, db: Session
    ) -> None:
        group_id = create_group(owner_client).json()["id"]
        entries = {
            e.kind: e for e in db.scalars(select(GroupEntry).where(GroupEntry.group_id == group_id))
        }
        assert set(entries) == {"resident", "admin"}
        # 利用者用はグループ作成時にコードを作り(FR-014)、管理者用は必要なときに発行する
        assert re.fullmatch(r"[a-z0-9]{6}", entries["resident"].code)
        assert entries["admin"].code is None
        assert entries["admin"].disabled_reason is None
        assert entries["resident"].entry_token != entries["admin"].entry_token
        assert len(entries["resident"].entry_token) >= 22


class TestListGroups:
    def test_lists_only_own_groups_with_roles(
        self, factory: Factory, owner_client: TestClient, new_client, frozen_clock
    ) -> None:
        first = create_group(owner_client, "ひだまり").json()
        # 作成順に並ぶことを確かめるため、作成時刻をずらす(DATETIME は秒単位)
        frozen_clock.advance(seconds=1)
        second = create_group(owner_client, "こもれび").json()

        other = factory.login(new_client(), factory.admin())
        create_group(other, "よそのグループ")

        groups = owner_client.get("/api/groups").json()
        assert groups == [first, second]

    def test_member_sees_member_role(
        self, factory: Factory, client: TestClient
    ) -> None:
        owner = factory.admin()
        member = factory.admin()
        group = factory.group(owner)
        factory.membership(group, member, "member")
        factory.login(client, member)

        assert client.get("/api/groups").json() == [
            {"id": group.id, "name": group.name, "role": "member"}
        ]

    def test_empty_when_not_a_member_of_anything(self, owner_client: TestClient) -> None:
        assert owner_client.get("/api/groups").json() == []

    def test_get_one_group(self, owner_client: TestClient) -> None:
        created = create_group(owner_client).json()
        response = owner_client.get(f"/api/groups/{created['id']}")
        assert response.status_code == 200
        assert response.json() == created


class TestEntriesView:
    def test_owner_sees_both_entries(
        self, owner_client: TestClient, db: Session, settings
    ) -> None:
        settings.app_base_url = "http://192.168.0.10:3000"
        group_id = create_group(owner_client).json()["id"]
        rows = {
            e.kind: e for e in db.scalars(select(GroupEntry).where(GroupEntry.group_id == group_id))
        }

        body = owner_client.get(f"/api/groups/{group_id}/entries").json()
        resident = body["resident"]
        assert resident["url"] == f"http://192.168.0.10:3000/e/{rows['resident'].entry_token}"
        assert resident["code"] == rows["resident"].code
        assert resident["status"] == "active"
        assert resident["disabled_reason"] is None

        assert body["admin"] == {
            "url": f"http://192.168.0.10:3000/admin/e/{rows['admin'].entry_token}",
            "code": None,
            "status": "not_issued",
            "expires_at": None,
            "disabled_reason": None,
        }

    def test_member_does_not_see_admin_entry(
        self, factory: Factory, client: TestClient
    ) -> None:
        owner = factory.admin()
        member = factory.admin()
        group = factory.group(owner)
        factory.membership(group, member, "member")
        factory.login(client, member)

        body = client.get(f"/api/groups/{group.id}/entries").json()
        assert "admin" not in body
        assert body["resident"]["status"] == "active"
