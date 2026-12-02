"""オーナー権限の付与と取り消し(US4、FR-034、FR-037、SC-012)。"""

from collections.abc import Callable
from dataclasses import dataclass

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models import Admin, CareGroup, Membership
from tests.conftest import Factory


@dataclass
class Scene:
    """オーナー1名とメンバー1名のグループ。"""

    group: CareGroup
    owner: Admin
    member: Admin
    owner_client: TestClient
    member_client: TestClient

    @property
    def members_path(self) -> str:
        return f"/api/groups/{self.group.id}/members"

    def role_path(self, admin: Admin) -> str:
        return f"{self.members_path}/{admin.id}/role"


@pytest.fixture
def scene(factory: Factory, new_client: Callable[[], TestClient]) -> Scene:
    owner = factory.admin(email="owner@example.com", name="オーナー")
    member = factory.admin(email="member@example.com", name="メンバー")
    group = factory.group(owner)
    factory.membership(group, member, "member")
    return Scene(
        group,
        owner,
        member,
        factory.login(new_client(), owner),
        factory.login(new_client(), member),
    )


def role_of(db: Session, group: CareGroup, admin: Admin) -> str:
    db.expire_all()
    return db.get(Membership, {"group_id": group.id, "admin_id": admin.id}).role


def set_role(client: TestClient, scene: Scene, admin: Admin, role: str):
    return client.put(scene.role_path(admin), json={"role": role})


class TestList:
    def test_owner_sees_all_members_with_roles(self, scene: Scene, factory: Factory) -> None:
        # 申請中の管理者は、まだメンバーではない
        factory.join_request(scene.group, factory.admin())

        response = scene.owner_client.get(scene.members_path)
        assert response.status_code == 200
        assert sorted(response.json(), key=lambda m: m["email"]) == [
            {
                "admin_id": scene.member.id,
                "name": "メンバー",
                "email": "member@example.com",
                "role": "member",
            },
            {
                "admin_id": scene.owner.id,
                "name": "オーナー",
                "email": "owner@example.com",
                "role": "owner",
            },
        ]

    def test_member_can_list_members_but_not_change_roles(self, scene: Scene) -> None:
        # 一覧を見るのは管理者の登録や変更にあたらないので、メンバーにも許す(FR-041)
        response = scene.member_client.get(scene.members_path)
        assert response.status_code == 200
        assert {m["email"] for m in response.json()} == {
            "member@example.com",
            "owner@example.com",
        }

        response = set_role(scene.member_client, scene, scene.member, "owner")
        assert response.status_code == 403
        assert response.json() == {"error": {"code": "owner_required"}}


class TestGrantAndRevoke:
    def test_grant_owner(self, scene: Scene, db: Session) -> None:
        response = set_role(scene.owner_client, scene, scene.member, "owner")
        assert response.status_code == 200
        assert response.json() == {
            "admin_id": scene.member.id,
            "name": "メンバー",
            "email": "member@example.com",
            "role": "owner",
        }
        assert role_of(db, scene.group, scene.member) == "owner"
        # 付与された管理者は、すぐにオーナーの操作ができる
        assert set_role(scene.member_client, scene, scene.owner, "owner").status_code == 200

    def test_revoke_another_owner(self, scene: Scene, db: Session) -> None:
        set_role(scene.owner_client, scene, scene.member, "owner")
        assert set_role(scene.owner_client, scene, scene.member, "member").status_code == 200
        assert role_of(db, scene.group, scene.member) == "member"
        assert set_role(scene.member_client, scene, scene.owner, "owner").status_code == 403

    def test_owner_can_revoke_own_role_when_another_owner_remains(
        self, scene: Scene, db: Session
    ) -> None:
        set_role(scene.owner_client, scene, scene.member, "owner")
        assert set_role(scene.owner_client, scene, scene.owner, "member").status_code == 200
        assert role_of(db, scene.group, scene.owner) == "member"
        # 取り消した後も、メンバーとして所属は続く
        assert scene.owner_client.get(f"/api/groups/{scene.group.id}").json()["role"] == "member"
        assert set_role(scene.owner_client, scene, scene.member, "owner").status_code == 403

    def test_last_owner_cannot_revoke_own_role(self, scene: Scene, db: Session) -> None:
        response = set_role(scene.owner_client, scene, scene.owner, "member")
        assert response.status_code == 409
        assert response.json() == {"error": {"code": "last_owner"}}
        assert role_of(db, scene.group, scene.owner) == "owner"

    def test_last_owner_is_protected_after_other_owners_left(
        self, scene: Scene, db: Session
    ) -> None:
        # 2人のオーナーが順に取り消しても、最後の1名は残る(SC-012)
        set_role(scene.owner_client, scene, scene.member, "owner")
        assert set_role(scene.member_client, scene, scene.owner, "member").status_code == 200
        response = set_role(scene.member_client, scene, scene.member, "member")
        assert response.status_code == 409
        assert role_of(db, scene.group, scene.member) == "owner"

    def test_setting_the_same_role_changes_nothing(self, scene: Scene, db: Session) -> None:
        assert set_role(scene.owner_client, scene, scene.owner, "owner").status_code == 200
        assert set_role(scene.owner_client, scene, scene.member, "member").status_code == 200
        assert role_of(db, scene.group, scene.owner) == "owner"
        assert role_of(db, scene.group, scene.member) == "member"

    def test_member_cannot_change_roles(self, scene: Scene, db: Session) -> None:
        response = set_role(scene.member_client, scene, scene.member, "owner")
        assert response.status_code == 403
        assert response.json() == {"error": {"code": "owner_required"}}
        assert role_of(db, scene.group, scene.member) == "member"

    def test_admin_outside_the_group_is_not_found(
        self, scene: Scene, factory: Factory, db: Session
    ) -> None:
        outsider = factory.admin()
        applicant = factory.admin()
        factory.join_request(scene.group, applicant)

        # 役割の変更で、所属していない管理者を所属させることはできない
        for admin in (outsider, applicant):
            response = set_role(scene.owner_client, scene, admin, "owner")
            assert response.status_code == 404
            assert response.json() == {"error": {"code": "not_found"}}
            db.expire_all()
            assert db.get(Membership, {"group_id": scene.group.id, "admin_id": admin.id}) is None

        response = scene.owner_client.put(
            f"{scene.members_path}/no-such-admin/role", json={"role": "owner"}
        )
        assert response.status_code == 404

    @pytest.mark.parametrize("body", [{}, {"role": "admin"}, {"role": ""}, {"role": None}])
    def test_invalid_role_is_rejected(self, scene: Scene, db: Session, body: dict) -> None:
        response = scene.owner_client.put(scene.role_path(scene.member), json=body)
        assert response.status_code == 422
        assert response.json() == {"error": {"code": "validation_error"}}
        assert role_of(db, scene.group, scene.member) == "member"

    def test_roles_are_per_group(self, scene: Scene, factory: Factory, db: Session) -> None:
        # オーナー権限はグループごと。別のグループでの役割には影響しない
        other = factory.group(scene.member, name="よそのグループ")
        factory.membership(other, scene.owner, "member")

        set_role(scene.owner_client, scene, scene.member, "owner")
        assert role_of(db, other, scene.owner) == "member"
        assert role_of(db, other, scene.member) == "owner"


class TestRemoveAndLeave:
    """管理者の除外と脱退(FR-046)。"""

    def remove(self, client: TestClient, scene: Scene, admin: Admin):
        return client.delete(f"{scene.members_path}/{admin.id}")

    def leave(self, client: TestClient, scene: Scene):
        return client.post(f"/api/groups/{scene.group.id}/leave")

    def test_owner_removes_a_member(self, scene: Scene, db: Session) -> None:
        assert self.remove(scene.owner_client, scene, scene.member).status_code == 204
        db.expire_all()
        assert db.get(Membership, {"group_id": scene.group.id, "admin_id": scene.member.id}) is None
        # 外された管理者には、グループは存在しないのと同じに見える(FR-031)
        for path in ("", "/residents", "/members"):
            assert scene.member_client.get(f"/api/groups/{scene.group.id}{path}").status_code == 404

    def test_owner_removes_another_owner(self, scene: Scene) -> None:
        set_role(scene.owner_client, scene, scene.member, "owner")
        assert self.remove(scene.owner_client, scene, scene.member).status_code == 204

    def test_member_cannot_remove_others(self, scene: Scene) -> None:
        response = self.remove(scene.member_client, scene, scene.owner)
        assert response.status_code == 403
        assert response.json() == {"error": {"code": "owner_required"}}

    def test_last_owner_cannot_be_removed_or_leave(self, scene: Scene, db: Session) -> None:
        for response in (
            self.remove(scene.owner_client, scene, scene.owner),
            self.leave(scene.owner_client, scene),
        ):
            assert response.status_code == 409
            assert response.json() == {"error": {"code": "last_owner"}}
        assert role_of(db, scene.group, scene.owner) == "owner"

    def test_member_can_leave(self, scene: Scene, db: Session) -> None:
        assert self.leave(scene.member_client, scene).status_code == 204
        db.expire_all()
        assert db.get(Membership, {"group_id": scene.group.id, "admin_id": scene.member.id}) is None
        assert scene.member_client.get("/api/groups").json() == []

    def test_owner_can_leave_when_another_owner_remains(self, scene: Scene) -> None:
        set_role(scene.owner_client, scene, scene.member, "owner")
        assert self.leave(scene.owner_client, scene).status_code == 204
        assert scene.owner_client.get(f"/api/groups/{scene.group.id}").status_code == 404

    def test_unknown_admin_is_not_found(self, scene: Scene, factory: Factory) -> None:
        outsider = factory.admin()
        assert self.remove(scene.owner_client, scene, outsider).status_code == 404

    def test_removed_admin_can_apply_again(self, scene: Scene, factory: Factory) -> None:
        # 外された後も、招待されれば戻れる
        self.remove(scene.owner_client, scene, scene.member)
        entry = factory.issue_admin_code(scene.group, "adm123")
        status = scene.member_client.get(f"/api/entries/{entry.entry_token}/join").json()
        assert status == {"status": "none"}
        response = scene.member_client.post(
            f"/api/entries/{entry.entry_token}/join", json={"code": "adm123"}
        )
        assert response.status_code == 202
