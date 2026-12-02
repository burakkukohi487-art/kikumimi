"""同名の登録の確認と承認(US5、FR-024〜030、SC-007、SC-010)。"""

from collections.abc import Callable
from dataclasses import dataclass

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import CareGroup, Device, GroupEntry, NameRequest, Resident
from tests.conftest import Factory, FrozenClock


@dataclass
class Scene:
    """「たろう」が登録済みのグループ。`old` はその端末、`admin` はオーナー。"""

    group: CareGroup
    entry: GroupEntry
    admin: TestClient
    old: TestClient
    new_client: Callable[[], TestClient]

    @property
    def requests_path(self) -> str:
        return f"/api/groups/{self.group.id}/name-requests"

    def start(self, client: TestClient, name: str = "たろう"):
        return client.post(
            f"/api/entries/{self.entry.entry_token}/resident",
            json={"name": name, "code": self.entry.code},
        )

    def apply(self, name: str = "たろう") -> TestClient:
        """別の端末から、登録済みの名前を入力する。"""
        client = self.new_client()
        assert self.start(client, name).status_code == 202
        return client

    def pending(self) -> list[dict]:
        response = self.admin.get(self.requests_path)
        assert response.status_code == 200
        return response.json()

    def decide(self, request_id: str, action: str, client: TestClient | None = None):
        return (client or self.admin).post(f"{self.requests_path}/{request_id}/{action}")


@pytest.fixture
def scene(factory: Factory, new_client: Callable[[], TestClient]) -> Scene:
    owner = factory.admin()
    group = factory.group(owner)
    entry = factory.entry(group)
    scene = Scene(group, entry, factory.login(new_client(), owner), new_client(), new_client)
    assert scene.start(scene.old).status_code == 201
    return scene


def state(client: TestClient) -> dict:
    return client.get("/api/device").json()


def count(db: Session, model: type) -> int:
    return db.scalar(select(func.count()).select_from(model))


class TestApply:
    def test_request_does_not_create_a_resident(self, scene: Scene, db: Session) -> None:
        device = scene.apply()
        assert count(db, Resident) == 1
        assert count(db, NameRequest) == 1
        # 承認されるまで、既存の利用者として使えない(SC-007)
        assert state(device) == {"state": "pending"}
        assert state(scene.old) == {"state": "registered", "name": "たろう"}

    def test_admin_sees_name_and_time_only(self, scene: Scene) -> None:
        scene.apply()
        body = scene.pending()
        assert len(body) == 1
        assert set(body[0]) == {"id", "name", "created_at"}
        assert body[0]["name"] == "たろう"

    def test_member_can_list_and_decide(self, scene: Scene, factory: Factory) -> None:
        # 本人かどうかの確認は日々の業務なので、オーナーに限らない
        member = factory.admin()
        factory.membership(scene.group, member, "member")
        client = factory.login(scene.new_client(), member)
        scene.apply()

        body = client.get(scene.requests_path).json()
        assert len(body) == 1
        assert scene.decide(body[0]["id"], "approve", client).status_code == 200

    def test_several_devices_make_separate_requests(self, scene: Scene) -> None:
        scene.apply()
        scene.apply()
        assert len(scene.pending()) == 2

    def test_pending_response_reveals_nothing_about_the_resident(self, scene: Scene) -> None:
        # 確認待ちの端末には、既存の利用者の名前や ID を返さない(FR-030)
        client = scene.new_client()
        response = scene.start(client)
        assert response.json() == {"state": "pending"}
        assert state(client) == {"state": "pending"}


class TestApprove:
    def test_new_device_becomes_the_resident_and_old_device_is_unregistered(
        self, scene: Scene, db: Session
    ) -> None:
        device = scene.apply()
        request_id = scene.pending()[0]["id"]

        response = scene.decide(request_id, "approve")
        assert response.status_code == 200

        assert state(device) == {"state": "registered", "name": "たろう"}
        # 旧端末からは、既存の利用者として使えなくなる(SC-010)
        assert state(scene.old) == {
            "state": "unregistered",
            "entry_token": scene.entry.entry_token,
        }
        assert scene.pending() == []
        # 利用者は増えず、結びつく端末は1台のまま(FR-020)
        assert count(db, Resident) == 1
        assert db.scalar(select(func.count()).where(Device.resident_id.is_not(None))) == 1

        request = db.get(NameRequest, request_id)
        assert request.status == "approved"
        assert request.decided_by is not None
        assert request.decided_at is not None

    def test_old_device_needs_confirmation_to_come_back(self, scene: Scene) -> None:
        device = scene.apply()
        scene.decide(scene.pending()[0]["id"], "approve")

        # 登録を失った旧端末が元の名前を入力すると、また同名の確認に進む
        assert scene.start(scene.old).status_code == 202
        assert state(scene.old) == {"state": "pending"}
        assert state(device) == {"state": "registered", "name": "たろう"}

    def test_resident_without_a_device_can_be_approved(self, scene: Scene) -> None:
        # 「利用者を切り替える」で端末を外した後に、別の端末から同じ名前で戻る
        scene.old.post("/api/device/switch")
        device = scene.apply()
        assert scene.decide(scene.pending()[0]["id"], "approve").status_code == 200
        assert state(device) == {"state": "registered", "name": "たろう"}

    def test_last_approval_wins_when_several_are_approved(self, scene: Scene, db: Session) -> None:
        devices = [scene.apply(), scene.apply()]
        ids = [r["id"] for r in scene.pending()]

        assert scene.decide(ids[0], "approve").status_code == 200
        # 同じ秒に申請すると一覧の順が申請の順と一致しないので、承認された端末を状態で見分ける
        first = next(d for d in devices if state(d)["state"] == "registered")
        second = next(d for d in devices if d is not first)
        assert state(second) == {"state": "pending"}
        assert scene.decide(ids[1], "approve").status_code == 200

        # 後の承認で端末が置き換わる
        assert state(second) == {"state": "registered", "name": "たろう"}
        assert state(first)["state"] == "unregistered"
        assert state(scene.old)["state"] == "unregistered"
        assert db.scalar(select(func.count()).where(Device.resident_id.is_not(None))) == 1


class TestReject:
    def test_device_is_guided_to_enter_another_name(self, scene: Scene, db: Session) -> None:
        device = scene.apply()
        response = scene.decide(scene.pending()[0]["id"], "reject")
        assert response.status_code == 200

        # 却下の応答にも、既存の利用者の情報を含めない(FR-030)
        assert state(device) == {"state": "rejected", "entry_token": scene.entry.entry_token}
        assert state(scene.old) == {"state": "registered", "name": "たろう"}
        assert scene.pending() == []
        assert count(db, Resident) == 1

    def test_notice_stays_until_acknowledged(self, scene: Scene) -> None:
        device = scene.apply()
        scene.decide(scene.pending()[0]["id"], "reject")

        # 開き直しても、案内は消えない
        for _ in range(3):
            assert state(device)["state"] == "rejected"

        response = device.post("/api/device/acknowledge")
        assert response.status_code == 200
        assert response.json() == {"entry_token": scene.entry.entry_token}
        assert state(device) == {
            "state": "unregistered",
            "entry_token": scene.entry.entry_token,
        }

    def test_rejected_device_can_register_with_another_name(
        self, scene: Scene, db: Session
    ) -> None:
        device = scene.apply()
        scene.decide(scene.pending()[0]["id"], "reject")

        device.post("/api/device/acknowledge")
        assert scene.start(device, "やまだ たろう").status_code == 201
        assert state(device) == {"state": "registered", "name": "やまだ たろう"}
        assert count(db, Resident) == 2
        # 新しい端末は作らず、同じ端末を使い続ける
        assert count(db, Device) == 2

    def test_registering_without_acknowledge_also_clears_the_notice(self, scene: Scene) -> None:
        # 画面が確認の API を呼び損ねても、古い案内が後から出てこない
        device = scene.apply()
        scene.decide(scene.pending()[0]["id"], "reject")
        assert scene.start(device, "はなこ").status_code == 201
        device.post("/api/device/switch")
        assert state(device)["state"] == "unregistered"

    def test_rejected_device_can_apply_again_and_be_rejected_again(self, scene: Scene) -> None:
        device = scene.apply()
        scene.decide(scene.pending()[0]["id"], "reject")
        device.post("/api/device/acknowledge")

        assert scene.start(device).status_code == 202
        assert state(device) == {"state": "pending"}
        scene.decide(scene.pending()[0]["id"], "reject")
        assert state(device)["state"] == "rejected"


class TestWithdraw:
    def test_withdraw_returns_to_the_entry(self, scene: Scene, db: Session) -> None:
        device = scene.apply()

        response = device.post("/api/device/withdraw")
        assert response.status_code == 200
        assert response.json() == {"entry_token": scene.entry.entry_token}

        assert state(device) == {
            "state": "unregistered",
            "entry_token": scene.entry.entry_token,
        }
        assert scene.pending() == []
        assert db.scalar(select(NameRequest.status)) == "withdrawn"

    def test_withdrawn_request_cannot_be_decided(self, scene: Scene) -> None:
        device = scene.apply()
        request_id = scene.pending()[0]["id"]
        device.post("/api/device/withdraw")

        response = scene.decide(request_id, "approve")
        assert response.status_code == 409
        assert response.json() == {"error": {"code": "already_decided"}}
        assert state(device)["state"] == "unregistered"
        assert state(scene.old) == {"state": "registered", "name": "たろう"}

    def test_device_can_register_another_name_after_withdrawing(self, scene: Scene) -> None:
        device = scene.apply()
        device.post("/api/device/withdraw")
        assert scene.start(device, "はなこ").status_code == 201

    def test_withdraw_and_acknowledge_without_a_request_still_succeed(
        self, scene: Scene, db: Session
    ) -> None:
        for path in ("/api/device/withdraw", "/api/device/acknowledge"):
            response = scene.old.post(path)
            assert response.status_code == 200
            assert response.json() == {"entry_token": scene.entry.entry_token}
        # 登録済みの端末の登録には影響しない
        assert state(scene.old) == {"state": "registered", "name": "たろう"}
        assert count(db, NameRequest) == 0

    def test_withdraw_after_approval_keeps_the_approval(self, scene: Scene) -> None:
        # 承認と取り下げが重なったら、先に行われた承認が有効で、取り下げは何もしない
        device = scene.apply()
        scene.decide(scene.pending()[0]["id"], "approve")
        assert device.post("/api/device/withdraw").status_code == 200
        assert state(device) == {"state": "registered", "name": "たろう"}

    def test_requires_a_device(self, client: TestClient) -> None:
        for path in ("/api/device/withdraw", "/api/device/acknowledge"):
            response = client.post(path)
            assert response.status_code == 401
            assert response.json() == {"error": {"code": "device_not_found"}}


class TestDecideTwice:
    @pytest.mark.parametrize("first", ["approve", "reject"])
    @pytest.mark.parametrize("second", ["approve", "reject"])
    def test_decided_request_cannot_be_decided_again(
        self, scene: Scene, db: Session, first: str, second: str
    ) -> None:
        device = scene.apply()
        request_id = scene.pending()[0]["id"]
        assert scene.decide(request_id, first).status_code == 200

        response = scene.decide(request_id, second)
        assert response.status_code == 409
        assert response.json() == {"error": {"code": "already_decided"}}
        # 最初の処理の結果が残る(FR-026)
        expected = {"approve": "registered", "reject": "rejected"}[first]
        assert state(device)["state"] == expected


class TestIsolation:
    def test_request_of_another_group_is_not_found(
        self, scene: Scene, factory: Factory, db: Session
    ) -> None:
        device = scene.apply()
        request_id = scene.pending()[0]["id"]

        other_owner = factory.admin()
        other_group = factory.group(other_owner, name="よそのグループ")
        other = factory.login(scene.new_client(), other_owner)
        assert other.get(f"/api/groups/{other_group.id}/name-requests").json() == []
        for action in ("approve", "reject"):
            path = f"/api/groups/{other_group.id}/name-requests/{request_id}/{action}"
            response = other.post(path)
            assert response.status_code == 404
            assert response.json() == {"error": {"code": "not_found"}}
        # 自分の所属しないグループのパスでも処理できない
        response = other.post(f"{scene.requests_path}/{request_id}/approve")
        assert response.status_code == 404

        assert state(device) == {"state": "pending"}
        assert db.get(NameRequest, request_id).status == "pending"

    def test_unknown_request_is_not_found(self, scene: Scene) -> None:
        response = scene.decide("no-such-request", "approve")
        assert response.status_code == 404
        assert response.json() == {"error": {"code": "not_found"}}


class TestExpiredDevice:
    def test_approving_an_expired_device_is_refused_and_keeps_the_old_device(
        self, scene: Scene, settings, frozen_clock: FrozenClock, db: Session
    ) -> None:
        # 展示では端末に有効期間がある。期間を過ぎた端末の申請は、承認しても使えないうえ、
        # 承認すると旧端末の登録が外れて、どの端末からも使えなくなる。承認を拒み、却下を促す
        settings.device_ttl_minutes = None
        old_device_id = db.scalar(select(Device.id).where(Device.resident_id.is_not(None)))
        settings.device_ttl_minutes = 30
        device = scene.apply()
        frozen_clock.advance(minutes=31)
        request_id = scene.pending()[0]["id"]

        assert state(device) == {"state": "none"}
        response = scene.decide(request_id, "approve")
        assert response.status_code == 409
        assert response.json() == {"error": {"code": "device_expired"}}
        # 何も変えない。旧端末は使い続けられ、申請は却下できる
        db.expire_all()
        assert db.get(NameRequest, request_id).status == "pending"
        assert db.get(Device, old_device_id).resident_id is not None
        assert state(scene.old)["state"] == "registered"
        assert scene.decide(request_id, "reject").status_code == 200

    def test_approving_before_the_period_ends_still_works(
        self, scene: Scene, settings, frozen_clock: FrozenClock
    ) -> None:
        settings.device_ttl_minutes = 30
        device = scene.apply()
        frozen_clock.advance(minutes=29)

        assert scene.decide(scene.pending()[0]["id"], "approve").status_code == 200
        assert state(device)["state"] == "registered"
