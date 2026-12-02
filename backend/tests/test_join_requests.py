"""管理者の参加申請(US4、FR-012、FR-013、FR-038)。"""

from collections.abc import Callable
from dataclasses import dataclass

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.errors import ApiError
from app.models import Admin, CareGroup, GroupEntry, JoinRequest, Membership
from app.services.requests import decide_join_request
from tests.conftest import Factory, FrozenClock, TestSession

CODE = "adm123"


@dataclass
class Scene:
    """オーナーのいるグループと、管理者用のコードを発行した入口。"""

    owner: Admin
    owner_client: TestClient
    group: CareGroup
    entry: GroupEntry

    @property
    def requests_path(self) -> str:
        return f"/api/groups/{self.group.id}/join-requests"


@pytest.fixture
def scene(factory: Factory, new_client: Callable[[], TestClient]) -> Scene:
    owner = factory.admin()
    group = factory.group(owner)
    entry = factory.issue_admin_code(group, CODE)
    return Scene(owner, factory.login(new_client(), owner), group, entry)


@pytest.fixture
def applicant(factory: Factory, new_client: Callable[[], TestClient]) -> TestClient:
    return factory.login(new_client(), factory.admin(email="applicant@example.com"))


def join(client: TestClient, entry: GroupEntry, code: str = CODE):
    return client.post(f"/api/entries/{entry.entry_token}/join", json={"code": code})


def count(db: Session, model: type) -> int:
    return db.scalar(select(func.count()).select_from(model))


def pending_id(scene: Scene) -> str:
    body = scene.owner_client.get(scene.requests_path).json()
    assert len(body) == 1
    return body[0]["id"]


def status_of(client: TestClient, entry: GroupEntry):
    return client.get(f"/api/entries/{entry.entry_token}/join")


class TestStatusBeforeCode:
    """入口を開いた時点で、コードを入力する前に自分の状態を知らせる(FR-045)。"""

    def test_member_sees_already_member_with_group(self, scene: Scene) -> None:
        response = status_of(scene.owner_client, scene.entry)
        assert response.status_code == 200
        assert response.json() == {
            "status": "already_member",
            "group_name": scene.group.name,
            "group_id": scene.group.id,
        }

    def test_applicant_sees_pending_without_group_id(
        self, scene: Scene, applicant: TestClient
    ) -> None:
        join(applicant, scene.entry)
        # 申請中の管理者はグループ名を知っているが、承認前なので ID は返さない(SC-011)
        assert status_of(applicant, scene.entry).json() == {
            "status": "pending",
            "group_name": scene.group.name,
        }

    def test_outsider_sees_nothing_about_the_group(
        self, scene: Scene, applicant: TestClient
    ) -> None:
        # 入口の URL を知っただけでは、どのグループかを明かさない(FR-040)
        response = status_of(applicant, scene.entry)
        assert response.json() == {"status": "none"}
        assert scene.group.name not in response.text

    def test_rejected_admin_can_apply_again(
        self, scene: Scene, applicant: TestClient
    ) -> None:
        join(applicant, scene.entry)
        scene.owner_client.post(f"{scene.requests_path}/{pending_id(scene)}/reject")
        assert status_of(applicant, scene.entry).json() == {"status": "none"}

    def test_does_not_count_or_need_a_code(
        self, scene: Scene, applicant: TestClient, db: Session
    ) -> None:
        for _ in range(6):
            status_of(applicant, scene.entry)
        db.expire_all()
        assert db.get(GroupEntry, scene.entry.id).failed_attempts == 0

    def test_resident_entry_and_unknown_entry_are_not_found(
        self, scene: Scene, applicant: TestClient, factory: Factory
    ) -> None:
        resident_entry = factory.entry(scene.group, "resident")
        for token in (resident_entry.entry_token, "no-such-entry"):
            response = applicant.get(f"/api/entries/{token}/join")
            assert response.status_code == 404
            assert response.json() == {"error": {"code": "not_found"}}


class TestApply:
    def test_creates_a_pending_request(
        self, scene: Scene, applicant: TestClient, db: Session
    ) -> None:
        response = join(applicant, scene.entry)
        assert response.status_code == 202
        # 申請者には、グループ名と状態だけを返す
        assert response.json() == {"group_name": scene.group.name, "status": "pending"}

        request = db.scalar(select(JoinRequest))
        assert request.status == "pending"
        assert request.group_id == scene.group.id
        # 承認されるまで、所属は作られない
        assert count(db, Membership) == 1

    def test_uppercase_code_is_accepted(self, scene: Scene, applicant: TestClient) -> None:
        assert join(applicant, scene.entry, CODE.upper()).status_code == 202

    def test_several_admins_can_apply_with_the_same_code(
        self, scene: Scene, factory: Factory, new_client: Callable[[], TestClient], db: Session
    ) -> None:
        # コードは使っても失効しない。期限内なら何人でも申請できる(FR-012)
        for _ in range(3):
            client = factory.login(new_client(), factory.admin())
            assert join(client, scene.entry).status_code == 202
        assert count(db, JoinRequest) == 3
        assert len(scene.owner_client.get(scene.requests_path).json()) == 3

    def test_applying_twice_keeps_one_pending_request(
        self, scene: Scene, applicant: TestClient, db: Session
    ) -> None:
        assert join(applicant, scene.entry).status_code == 202
        response = join(applicant, scene.entry)
        assert response.status_code == 202
        assert response.json()["status"] == "pending"
        assert count(db, JoinRequest) == 1

    def test_member_is_told_they_already_belong(
        self, scene: Scene, factory: Factory, new_client: Callable[[], TestClient], db: Session
    ) -> None:
        member = factory.admin()
        factory.membership(scene.group, member, "member")
        for client in (scene.owner_client, factory.login(new_client(), member)):
            response = join(client, scene.entry)
            assert response.status_code == 200
            assert response.json() == {
                "group_name": scene.group.name,
                "status": "already_member",
            }
        assert count(db, JoinRequest) == 0
        assert count(db, Membership) == 2

    def test_wrong_code_is_counted_and_reveals_nothing(
        self, scene: Scene, applicant: TestClient, factory: Factory, db: Session
    ) -> None:
        for code in ("zzzzzz", "", "adm12", "あいうえおか"):
            response = join(applicant, scene.entry, code)
            assert response.status_code == 400
            assert response.json() == {"error": {"code": "invalid_code"}}
            assert scene.group.name not in response.text
        assert factory.entry(scene.group, "admin").failed_attempts == 4
        assert count(db, JoinRequest) == 0

    def test_resident_code_is_a_wrong_code(
        self, scene: Scene, applicant: TestClient, factory: Factory
    ) -> None:
        # 利用者用のコードでは、管理者として参加できない(FR-009)
        resident_code = factory.entry(scene.group, "resident").code
        assert join(applicant, scene.entry, resident_code).status_code == 400
        assert factory.entry(scene.group, "admin").failed_attempts == 1

    def test_fifth_wrong_code_disables_the_code(
        self, scene: Scene, applicant: TestClient, factory: Factory
    ) -> None:
        for _ in range(4):
            assert join(applicant, scene.entry, "zzzzzz").status_code == 400
        response = join(applicant, scene.entry, "zzzzzz")
        assert response.status_code == 409
        assert response.json() == {"error": {"code": "code_unavailable"}}

        stored = factory.entry(scene.group, "admin")
        assert stored.code is None
        assert stored.disabled_reason == "too_many_failures"
        # 手動の無効化と同じく、期限も消す。無効なコードに古い期限を残さない
        assert stored.expires_at is None
        admin_view = scene.owner_client.get(f"/api/groups/{scene.group.id}/entries").json()
        assert admin_view["admin"]["status"] == "disabled"
        assert admin_view["admin"]["expires_at"] is None
        assert join(applicant, scene.entry).status_code == 409

    def test_success_resets_the_count(
        self, scene: Scene, applicant: TestClient, factory: Factory
    ) -> None:
        join(applicant, scene.entry, "zzzzzz")
        assert join(applicant, scene.entry).status_code == 202
        assert factory.entry(scene.group, "admin").failed_attempts == 0

    def test_code_expires_after_thirty_minutes(
        self,
        factory: Factory,
        new_client: Callable[[], TestClient],
        frozen_clock: FrozenClock,
        db: Session,
    ) -> None:
        owner = factory.admin()
        group = factory.group(owner)
        entry = factory.issue_admin_code(group, CODE)
        early = factory.login(new_client(), factory.admin())
        late = factory.login(new_client(), factory.admin())

        frozen_clock.advance(minutes=29, seconds=59)
        assert join(early, entry).status_code == 202

        frozen_clock.advance(seconds=1)
        for code in (CODE, "zzzzzz"):
            response = join(late, entry, code)
            assert response.status_code == 409
            assert response.json() == {"error": {"code": "code_unavailable"}}
        # 期限切れの間の入力は、入力ミスに数えない
        assert factory.entry(group, "admin").failed_attempts == 0
        assert count(db, JoinRequest) == 1

    def test_not_issued_code_is_unavailable(
        self, factory: Factory, applicant: TestClient
    ) -> None:
        group = factory.group(factory.admin())
        entry = factory.entry(group, "admin")
        response = join(applicant, entry)
        assert response.status_code == 409
        assert response.json() == {"error": {"code": "code_unavailable"}}

    def test_resident_entry_and_unknown_entry_are_not_found(
        self, scene: Scene, applicant: TestClient, factory: Factory
    ) -> None:
        resident_entry = factory.entry(scene.group, "resident")
        response = join(applicant, resident_entry, resident_entry.code)
        assert response.status_code == 404
        assert response.json() == {"error": {"code": "not_found"}}
        assert factory.entry(scene.group, "resident").failed_attempts == 0

        response = applicant.post("/api/entries/unknown-token/join", json={"code": CODE})
        assert response.status_code == 404

    def test_requires_login(self, scene: Scene, client: TestClient) -> None:
        response = join(client, scene.entry)
        assert response.status_code == 401
        assert response.json() == {"error": {"code": "not_authenticated"}}

    @pytest.mark.parametrize("body", [{}, {"code": 123456}, {"code": CODE, "extra": 1}])
    def test_malformed_body_is_rejected(
        self, scene: Scene, applicant: TestClient, body: dict
    ) -> None:
        response = applicant.post(f"/api/entries/{scene.entry.entry_token}/join", json=body)
        assert response.status_code == 422


class TestApplicantView:
    def test_applicant_sees_only_group_name_and_status(
        self, scene: Scene, applicant: TestClient
    ) -> None:
        join(applicant, scene.entry)
        body = applicant.get("/api/me/join-requests").json()
        assert len(body) == 1
        assert set(body[0]) == {"id", "group_name", "status", "created_at"}
        assert body[0]["group_name"] == scene.group.name
        assert body[0]["status"] == "pending"
        # グループの ID は返さない。承認されるまで、グループの画面を開く手がかりを渡さない
        assert scene.group.id not in str(body)

    def test_pending_applicant_cannot_open_the_group(
        self, scene: Scene, applicant: TestClient
    ) -> None:
        join(applicant, scene.entry)
        base = f"/api/groups/{scene.group.id}"
        for path in ("", "/residents", "/entries", "/notifications", "/members"):
            response = applicant.get(base + path)
            assert response.status_code == 404, path
        assert applicant.get("/api/groups").json() == []

    def test_empty_when_never_applied(self, applicant: TestClient) -> None:
        assert applicant.get("/api/me/join-requests").json() == []

    def test_requests_of_other_admins_are_not_listed(
        self, scene: Scene, applicant: TestClient, factory: Factory, new_client
    ) -> None:
        join(factory.login(new_client(), factory.admin()), scene.entry)
        assert applicant.get("/api/me/join-requests").json() == []


class TestDecideAfterLosingOwnership:
    """権限の確認(依存)を通った後に、オーナーでなくなった管理者の処理。

    API では、依存の確認とサービスの処理の間に権限が変わる瞬間を作れないので、
    依存を通った後の状態として、サービスを直接呼ぶ。
    """

    @pytest.mark.parametrize("approve", [True, False])
    def test_demoted_owner_cannot_decide(
        self, scene: Scene, applicant: TestClient, factory: Factory, approve: bool
    ) -> None:
        join(applicant, scene.entry)
        request_id = pending_id(scene)
        demoted = factory.admin()
        factory.membership(scene.group, demoted, role="member")

        with TestSession() as session:
            with pytest.raises(ApiError) as raised:
                decide_join_request(
                    session, scene.group.id, request_id, demoted, approve=approve
                )
        assert (raised.value.status, raised.value.code) == (403, "owner_required")
        # 申請は確認待ちのまま残り、申請者は所属しない
        assert pending_id(scene) == request_id

    def test_removed_owner_cannot_decide(
        self, scene: Scene, applicant: TestClient, factory: Factory
    ) -> None:
        join(applicant, scene.entry)
        request_id = pending_id(scene)
        removed = factory.admin()

        with TestSession() as session:
            with pytest.raises(ApiError) as raised:
                decide_join_request(session, scene.group.id, request_id, removed, approve=True)
        assert (raised.value.status, raised.value.code) == (403, "owner_required")


class TestDecide:
    def test_owner_lists_pending_requests_only(
        self, scene: Scene, applicant: TestClient, factory: Factory
    ) -> None:
        factory.join_request(scene.group, factory.admin(), status="rejected")
        factory.join_request(scene.group, factory.admin(), status="approved")
        join(applicant, scene.entry)

        body = scene.owner_client.get(scene.requests_path).json()
        assert len(body) == 1
        # 名前は重複しうるので、誰の申請かを見分けられるようメールアドレスも返す(FR-043)
        assert set(body[0]) == {"id", "name", "email", "created_at"}
        assert body[0]["email"] == "applicant@example.com"
        assert body[0]["name"]

    def test_approve_makes_the_applicant_a_member(
        self, scene: Scene, applicant: TestClient, factory: Factory, db: Session
    ) -> None:
        factory.resident(scene.group, "たろう")
        join(applicant, scene.entry)
        request_id = pending_id(scene)

        response = scene.owner_client.post(f"{scene.requests_path}/{request_id}/approve")
        assert response.status_code == 200

        assert applicant.get("/api/groups").json() == [
            {"id": scene.group.id, "name": scene.group.name, "role": "member"}
        ]
        residents = applicant.get(f"/api/groups/{scene.group.id}/residents")
        assert [r["name"] for r in residents.json()] == ["たろう"]
        assert applicant.get("/api/me/join-requests").json()[0]["status"] == "approved"
        assert scene.owner_client.get(scene.requests_path).json() == []

        request = db.get(JoinRequest, request_id)
        assert request.decided_by == scene.owner.id
        assert request.decided_at is not None

    def test_reject_keeps_the_applicant_out(
        self, scene: Scene, applicant: TestClient, db: Session
    ) -> None:
        join(applicant, scene.entry)
        request_id = pending_id(scene)

        response = scene.owner_client.post(f"{scene.requests_path}/{request_id}/reject")
        assert response.status_code == 200

        assert applicant.get("/api/groups").json() == []
        assert applicant.get(f"/api/groups/{scene.group.id}/residents").status_code == 404
        assert applicant.get("/api/me/join-requests").json()[0]["status"] == "rejected"
        assert count(db, Membership) == 1

    def test_rejected_applicant_can_apply_again(
        self, scene: Scene, applicant: TestClient, db: Session, frozen_clock: FrozenClock
    ) -> None:
        join(applicant, scene.entry)
        first = pending_id(scene)
        scene.owner_client.post(f"{scene.requests_path}/{first}/reject")

        frozen_clock.advance(minutes=1)
        assert join(applicant, scene.entry).status_code == 202
        second = pending_id(scene)
        assert second != first
        assert count(db, JoinRequest) == 2
        # 申請者には、最新の申請だけを見せる
        mine = applicant.get("/api/me/join-requests").json()
        assert [r["status"] for r in mine] == ["pending"]

        scene.owner_client.post(f"{scene.requests_path}/{second}/approve")
        assert applicant.get(f"/api/groups/{scene.group.id}").status_code == 200

    def test_reapplying_in_the_same_second_shows_the_new_request(
        self, scene: Scene, applicant: TestClient
    ) -> None:
        # 作成時刻が秒まで同じでも、処理済みの古い申請を最新として見せない
        join(applicant, scene.entry)
        scene.owner_client.post(f"{scene.requests_path}/{pending_id(scene)}/reject")
        join(applicant, scene.entry)
        mine = applicant.get("/api/me/join-requests").json()
        assert [r["status"] for r in mine] == ["pending"]

    @pytest.mark.parametrize("first", ["approve", "reject"])
    @pytest.mark.parametrize("second", ["approve", "reject"])
    def test_decided_request_cannot_be_decided_again(
        self, scene: Scene, applicant: TestClient, db: Session, first: str, second: str
    ) -> None:
        join(applicant, scene.entry)
        request_id = pending_id(scene)
        base = f"{scene.requests_path}/{request_id}"
        assert scene.owner_client.post(f"{base}/{first}").status_code == 200

        response = scene.owner_client.post(f"{scene.requests_path}/{request_id}/{second}")
        assert response.status_code == 409
        assert response.json() == {"error": {"code": "already_decided"}}
        # 最初の処理の結果が残る
        expected = {"approve": "approved", "reject": "rejected"}[first]
        db.expire_all()
        assert db.get(JoinRequest, request_id).status == expected
        assert count(db, Membership) == (2 if first == "approve" else 1)

    @pytest.mark.parametrize("how", ["expired", "disabled", "reissued"])
    def test_request_can_be_decided_after_the_code_is_gone(
        self,
        scene: Scene,
        applicant: TestClient,
        frozen_clock: FrozenClock,
        how: str,
    ) -> None:
        join(applicant, scene.entry)
        request_id = pending_id(scene)
        if how == "expired":
            frozen_clock.advance(hours=2)
        else:
            action = "disable" if how == "disabled" else "issue"
            path = f"/api/groups/{scene.group.id}/entries/admin/{action}"
            assert scene.owner_client.post(path).status_code == 200

        response = scene.owner_client.post(f"{scene.requests_path}/{request_id}/approve")
        assert response.status_code == 200
        assert applicant.get(f"/api/groups/{scene.group.id}").status_code == 200

    def test_request_of_another_group_is_not_found(
        self, scene: Scene, applicant: TestClient, factory: Factory, new_client, db: Session
    ) -> None:
        join(applicant, scene.entry)
        request_id = pending_id(scene)

        # 別のグループのオーナーが、自分のグループのパスで他のグループの申請を処理しようとする
        other_owner = factory.admin()
        other_group = factory.group(other_owner, name="よそのグループ")
        other_client = factory.login(new_client(), other_owner)
        for action in ("approve", "reject"):
            path = f"/api/groups/{other_group.id}/join-requests/{request_id}/{action}"
            response = other_client.post(path)
            assert response.status_code == 404
            assert response.json() == {"error": {"code": "not_found"}}
            # 存在しない ID と見分けがつかない
            missing = other_client.post(
                f"/api/groups/{other_group.id}/join-requests/no-such-request/{action}"
            )
            assert missing.status_code == 404
            assert missing.json() == response.json()

        assert db.get(JoinRequest, request_id).status == "pending"
        assert count(db, Membership) == 2
