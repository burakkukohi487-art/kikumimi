"""管理画面の通知(FR-013、FR-036、005 FR-015)。"""

import uuid
from collections.abc import Callable
from dataclasses import dataclass

import pytest
from fastapi.testclient import TestClient

from app.models import CareGroup
from tests.conftest import Factory


@dataclass
class Scene:
    group: CareGroup
    owner_client: TestClient
    member_client: TestClient
    new_client: Callable[[], TestClient]

    @property
    def path(self) -> str:
        return f"/api/groups/{self.group.id}/notifications"

    def owner_view(self) -> dict:
        return self.owner_client.get(self.path).json()

    def member_view(self) -> dict:
        return self.member_client.get(self.path).json()


@pytest.fixture
def scene(factory: Factory, new_client: Callable[[], TestClient]) -> Scene:
    owner = factory.admin()
    member = factory.admin()
    group = factory.group(owner)
    factory.membership(group, member, "member")
    factory.update_entry(group, "resident", code="abc123")
    factory.issue_admin_code(group, "adm123")
    return Scene(
        group,
        factory.login(new_client(), owner),
        factory.login(new_client(), member),
        new_client,
    )


def fail_resident_entry(scene: Scene, factory: Factory, times: int = 5) -> None:
    token = factory.entry(scene.group, "resident").entry_token
    for _ in range(times):
        scene.new_client().post(
            f"/api/entries/{token}/resident", json={"name": "たろう", "code": "zzzzzz"}
        )


def fail_admin_entry(scene: Scene, factory: Factory, times: int = 5) -> None:
    token = factory.entry(scene.group, "admin").entry_token
    outsider = factory.login(scene.new_client(), factory.admin())
    for _ in range(times):
        outsider.post(f"/api/entries/{token}/join", json={"code": "zzzzzz"})


def test_nothing_to_notify(scene: Scene) -> None:
    expected = {
        "pending_join_requests": 0,
        "pending_name_requests": 0,
        "disabled_entries": [],
        "open_wishes": 0,
        "unconfirmed_health_checks": 0,
        "unconfirmed_negative_health_checks": 0,
    }
    assert scene.owner_client.get(scene.path).status_code == 200
    assert scene.owner_view() == expected
    assert scene.member_view() == expected


class TestJoinRequests:
    def test_only_owner_sees_the_number(self, scene: Scene, factory: Factory) -> None:
        factory.join_request(scene.group, factory.admin())
        factory.join_request(scene.group, factory.admin())
        # 処理済みの申請は数えない
        factory.join_request(scene.group, factory.admin(), status="rejected")

        assert scene.owner_view()["pending_join_requests"] == 2
        # メンバーは申請を処理できないので、件数も知らせない
        assert scene.member_view()["pending_join_requests"] == 0

    def test_number_goes_down_when_decided(self, scene: Scene, factory: Factory) -> None:
        request = factory.join_request(scene.group, factory.admin())
        assert scene.owner_view()["pending_join_requests"] == 1

        path = f"/api/groups/{scene.group.id}/join-requests/{request.id}/approve"
        assert scene.owner_client.post(path).status_code == 200
        assert scene.owner_view()["pending_join_requests"] == 0

    def test_requests_of_other_groups_are_not_counted(
        self, scene: Scene, factory: Factory
    ) -> None:
        other = factory.group(factory.admin(), name="よそのグループ")
        factory.join_request(other, factory.admin())
        assert scene.owner_view()["pending_join_requests"] == 0


class TestDisabledEntries:
    def test_resident_entry_disabled_by_failures_is_shown_to_everyone(
        self, scene: Scene, factory: Factory
    ) -> None:
        fail_resident_entry(scene, factory, times=4)
        assert scene.owner_view()["disabled_entries"] == []

        fail_resident_entry(scene, factory, times=1)
        assert scene.owner_view()["disabled_entries"] == ["resident"]
        assert scene.member_view()["disabled_entries"] == ["resident"]

    def test_admin_entry_is_shown_to_members_too(self, scene: Scene, factory: Factory) -> None:
        # 管理者用の入口はメンバーに見せないが、無効になったことは全管理者に知らせる(FR-036)
        fail_admin_entry(scene, factory)
        assert scene.owner_view()["disabled_entries"] == ["admin"]
        assert scene.member_view()["disabled_entries"] == ["admin"]

    def test_both_entries(self, scene: Scene, factory: Factory) -> None:
        fail_admin_entry(scene, factory)
        fail_resident_entry(scene, factory)
        assert scene.member_view()["disabled_entries"] == ["resident", "admin"]

    def test_manual_disable_is_not_a_notification(self, scene: Scene) -> None:
        base = f"/api/groups/{scene.group.id}/entries"
        assert scene.owner_client.post(f"{base}/resident/disable").status_code == 200
        assert scene.owner_client.post(f"{base}/admin/disable").status_code == 200
        assert scene.owner_view()["disabled_entries"] == []

    def test_manual_disable_does_not_hide_the_notification(
        self, scene: Scene, factory: Factory
    ) -> None:
        # 入力ミスで無効になった入口を、無効化の操作で通知ごと消してしまわない
        fail_resident_entry(scene, factory)
        path = f"/api/groups/{scene.group.id}/entries/resident/disable"
        assert scene.member_client.post(path).status_code == 200
        assert scene.member_view()["disabled_entries"] == ["resident"]

    def test_reissue_clears_the_notification(self, scene: Scene, factory: Factory) -> None:
        fail_resident_entry(scene, factory)
        fail_admin_entry(scene, factory)
        base = f"/api/groups/{scene.group.id}/entries"

        assert scene.member_client.post(f"{base}/resident/issue").status_code == 200
        assert scene.owner_view()["disabled_entries"] == ["admin"]
        assert scene.owner_client.post(f"{base}/admin/issue").status_code == 200
        assert scene.member_view()["disabled_entries"] == []

    def test_other_groups_are_not_shown(self, scene: Scene, factory: Factory) -> None:
        other = factory.group(factory.admin(), name="よそのグループ")
        factory.update_entry(other, "resident", code=None, disabled_reason="too_many_failures")
        assert scene.owner_view()["disabled_entries"] == []


class TestNameRequests:
    """同名の申請の通知(FR-025)。"""

    def apply(self, scene: Scene, factory: Factory, name: str = "たろう") -> TestClient:
        entry = factory.entry(scene.group, "resident")
        client = scene.new_client()
        client.post(
            f"/api/entries/{entry.entry_token}/resident", json={"name": name, "code": entry.code}
        )
        return client

    def test_all_admins_see_the_number(self, scene: Scene, factory: Factory) -> None:
        self.apply(scene, factory)  # 最初の入力は登録になる
        assert scene.owner_view()["pending_name_requests"] == 0

        self.apply(scene, factory)
        self.apply(scene, factory)
        # 参加申請と違い、メンバーにも実数を返す。メンバーも処理できるためである
        assert scene.owner_view()["pending_name_requests"] == 2
        assert scene.member_view()["pending_name_requests"] == 2

    @pytest.mark.parametrize("action", ["approve", "reject"])
    def test_number_goes_down_when_decided(
        self, scene: Scene, factory: Factory, action: str
    ) -> None:
        self.apply(scene, factory)
        self.apply(scene, factory)
        base = f"/api/groups/{scene.group.id}/name-requests"
        request_id = scene.member_client.get(base).json()[0]["id"]

        assert scene.member_client.post(f"{base}/{request_id}/{action}").status_code == 200
        assert scene.owner_view()["pending_name_requests"] == 0

    def test_number_goes_down_when_withdrawn(self, scene: Scene, factory: Factory) -> None:
        self.apply(scene, factory)
        device = self.apply(scene, factory)
        assert scene.owner_view()["pending_name_requests"] == 1

        device.post("/api/device/withdraw")
        assert scene.owner_view()["pending_name_requests"] == 0

    def test_requests_of_other_groups_are_not_counted(
        self, scene: Scene, factory: Factory
    ) -> None:
        other = factory.group(factory.admin(), name="よそのグループ")
        resident = factory.resident(other, "たろう")
        factory.name_request(other, resident, factory.device(other))
        assert scene.owner_view()["pending_name_requests"] == 0


class TestOpenWishes:
    """未対応の要望の通知(005 FR-015)。"""

    def test_all_admins_see_the_number(self, scene: Scene, factory: Factory) -> None:
        resident = factory.resident(scene.group, "たろう")
        factory.wish(resident)
        factory.wish(resident, category="talk")
        # 対応済みは数えない
        factory.wish(resident, status="done", done_by=factory.admin())

        # 要望はメンバーも対応できるので、オーナーとメンバーに同じ実数を返す
        assert scene.owner_view()["open_wishes"] == 2
        assert scene.member_view()["open_wishes"] == 2

    def test_sent_wish_is_counted(self, scene: Scene, factory: Factory) -> None:
        resident = factory.resident(scene.group, "たろう")
        device = factory.use_device(scene.new_client(), factory.device(scene.group, resident))
        response = device.post(
            "/api/device/wishes",
            json={"submission_id": "0b8a3f5e-6f0e-4d33-9c39-0f3a4f3d2a11", "category": "drink"},
        )
        assert response.status_code == 201
        assert scene.owner_view()["open_wishes"] == 1

    def test_wishes_of_other_groups_are_not_counted(
        self, scene: Scene, factory: Factory
    ) -> None:
        other = factory.group(factory.admin(), name="よそのグループ")
        factory.wish(factory.resident(other, "たろう"))
        assert scene.owner_view()["open_wishes"] == 0

    def test_removed_resident_is_not_counted(self, scene: Scene, factory: Factory) -> None:
        # 登録解除で要望も消えるので、通知の数からも消える(FR-022)
        resident = factory.resident(scene.group, "たろう")
        factory.wish(resident)
        assert scene.owner_view()["open_wishes"] == 1

        path = f"/api/groups/{scene.group.id}/residents/{resident.id}"
        assert scene.member_client.delete(path).status_code == 204
        assert scene.owner_view()["open_wishes"] == 0


class TestHealthChecks:
    """未確認の体調の記録の通知(005 FR-015、research R7)。"""

    @staticmethod
    def counts(view: dict) -> tuple[int, int]:
        return view["unconfirmed_health_checks"], view["unconfirmed_negative_health_checks"]

    def test_unconfirmed_records_are_counted_for_everyone(
        self, scene: Scene, factory: Factory
    ) -> None:
        resident = factory.resident(scene.group, "たろう")
        factory.health_check(resident)
        factory.health_check(resident, has_negative=True)
        factory.health_check(factory.resident(scene.group, "はなこ"), has_negative=True)

        # 参加申請と違い、メンバーにも実数を返す
        assert self.counts(scene.owner_view()) == (3, 2)
        assert self.counts(scene.member_view()) == (3, 2)

    def test_confirmed_records_are_not_counted(self, scene: Scene, factory: Factory) -> None:
        resident = factory.resident(scene.group, "たろう")
        confirmer = factory.admin()
        factory.health_check(resident, confirmed_by=confirmer)
        factory.health_check(resident, has_negative=True, confirmed_by=confirmer)
        factory.health_check(resident, has_negative=True)

        assert self.counts(scene.owner_view()) == (1, 1)

    def test_records_sent_through_the_api_are_counted(
        self, scene: Scene, factory: Factory
    ) -> None:
        device = factory.use_device(
            scene.new_client(), factory.device(scene.group, factory.resident(scene.group))
        )
        set_id = device.get("/api/device/health-questions").json()["question_set_id"]
        for answers in ([0, 0, 0], [0, 0, 2]):
            response = device.post(
                "/api/device/health-checks",
                json={
                    "submission_id": str(uuid.uuid4()),
                    "question_set_id": set_id,
                    "answers": answers,
                },
            )
            assert response.status_code == 201

        assert self.counts(scene.member_view()) == (2, 1)

    def test_records_of_other_groups_are_not_counted(
        self, scene: Scene, factory: Factory
    ) -> None:
        other = factory.group(factory.admin(), name="よそのグループ")
        factory.health_check(factory.resident(other, "たろう"), has_negative=True)
        assert self.counts(scene.owner_view()) == (0, 0)
