"""管理グループの作成と表示(US1、US3、FR-007、FR-008、FR-014)。"""

import re

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import GroupEntry, HealthQuestionSet, Membership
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
        [
            ("  ひだまり  ", "ひだまり"),
            ("　ひだまり　", "ひだまり"),
            ("あ" * 50, "あ" * 50),
            # 濁点が分かれた形(macOS から貼り付けた文字など)は、合成済みの形にそろえて数える。
            # 「が」は「か」と濁点の2つのコードポイントでも、1文字として50文字までに入る。
            # 画面(frontend/src/lib/text.ts)の数え方と同じにするため
            ("が" * 50, "が" * 50),
        ],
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

    def test_default_health_questions_are_created_with_the_group(
        self, owner_client: TestClient, db: Session
    ) -> None:
        # 作ったばかりのグループでも、利用者がすぐ体調を記録できる(005 FR-002)
        group_id = create_group(owner_client).json()["id"]
        sets = db.scalars(
            select(HealthQuestionSet).where(HealthQuestionSet.group_id == group_id)
        ).all()
        assert [s.version for s in sets] == [1]
        assert sets[0].created_by is None
        assert [q["text"] for q in sets[0].questions] == [
            "体の調子",
            "よく眠れましたか",
            "食欲はありますか",
        ]
        negatives = [c["text"] for q in sets[0].questions for c in q["choices"] if c["negative"]]
        assert negatives == ["つらい", "眠れなかった", "ない"]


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


class TestResidents:
    """利用者一覧(US3、FR-031)。"""

    def test_lists_name_and_registration_date_only(
        self, factory: Factory, client: TestClient, frozen_clock
    ) -> None:
        owner = factory.admin()
        group = factory.group(owner)
        first = factory.resident(group, "たろう")
        # 登録順に並ぶことを確かめるため、登録の時刻をずらす(DATETIME は秒単位)
        frozen_clock.advance(seconds=1)
        second = factory.resident(group, "はなこ")
        # 端末の有無は一覧に影響しない。切り替えた後も利用者は残る
        factory.device(group, first)
        factory.login(client, owner)

        response = client.get(f"/api/groups/{group.id}/residents")
        assert response.status_code == 200
        body = response.json()
        assert [r["name"] for r in body] == ["たろう", "はなこ"]
        assert [r["id"] for r in body] == [first.id, second.id]
        # 端末やグループの情報など、余計な項目を返さない
        assert all(set(r) == {"id", "name", "created_at"} for r in body)
        # ブラウザが現地時刻と取り違えないよう、UTC であることを明示する
        pattern = r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ"
        assert all(re.fullmatch(pattern, r["created_at"]) for r in body)

    def test_empty_when_no_residents(self, factory: Factory, client: TestClient) -> None:
        owner = factory.admin()
        group = factory.group(owner)
        factory.login(client, owner)

        response = client.get(f"/api/groups/{group.id}/residents")
        assert response.status_code == 200
        assert response.json() == []

    def test_residents_of_groups_do_not_mix(self, factory: Factory, client: TestClient) -> None:
        # 2つのグループに所属する管理者でも、選んだグループの利用者だけが返る
        admin = factory.admin()
        first = factory.group(admin, name="ひだまり")
        second = factory.group(admin, name="こもれび")
        factory.resident(first, "たろう")
        factory.resident(second, "はなこ")
        # 同じ名前の利用者が別のグループにいても、混ざらない
        factory.resident(second, "たろう")
        factory.login(client, admin)

        def names(group) -> list[str]:
            body = client.get(f"/api/groups/{group.id}/residents").json()
            return sorted(r["name"] for r in body)

        assert names(first) == ["たろう"]
        assert names(second) == ["たろう", "はなこ"]

    def test_member_can_list_residents(self, factory: Factory, client: TestClient) -> None:
        group = factory.group(factory.admin())
        member = factory.admin()
        factory.membership(group, member, "member")
        factory.resident(group, "たろう")
        factory.login(client, member)

        body = client.get(f"/api/groups/{group.id}/residents").json()
        assert [r["name"] for r in body] == ["たろう"]

    def test_pending_name_request_does_not_add_a_resident(
        self, factory: Factory, client: TestClient, new_client
    ) -> None:
        owner = factory.admin()
        group = factory.group(owner)
        entry = factory.entry(group)
        for _ in range(2):
            new_client().post(
                f"/api/entries/{entry.entry_token}/resident",
                json={"name": "たろう", "code": entry.code},
            )
        factory.login(client, owner)

        body = client.get(f"/api/groups/{group.id}/residents").json()
        assert [r["name"] for r in body] == ["たろう"]
