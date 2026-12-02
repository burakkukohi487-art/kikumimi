"""利用者の利用開始と端末の記憶(US2、FR-017〜021)。"""

from collections.abc import Callable
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.deps import DEVICE_COOKIE
from app.models import CareGroup, Device, GroupEntry, NameRequest, Resident
from tests.conftest import Factory, FrozenClock

# Chrome が Cookie に許す最長の期限(R5)
MAX_AGE_400_DAYS = 400 * 24 * 60 * 60


def start(client: TestClient, entry: GroupEntry, name: str, code: str | None = None):
    return client.post(
        f"/api/entries/{entry.entry_token}/resident",
        json={"name": name, "code": entry.code if code is None else code},
    )


def device_cookie_header(response) -> str:
    headers = response.headers.get_list("set-cookie")
    return next(h for h in headers if h.startswith(f"{DEVICE_COOKIE}=")).lower()


def max_age(response) -> int:
    header = device_cookie_header(response)
    return int(next(p for p in header.split("; ") if p.startswith("max-age=")).split("=")[1])


@pytest.fixture
def group(factory: Factory) -> CareGroup:
    return factory.group(factory.admin())


@pytest.fixture
def entry(factory: Factory, group: CareGroup) -> GroupEntry:
    return factory.entry(group, "resident")


def count(db: Session, model: type) -> int:
    return db.scalar(select(func.count()).select_from(model))


class TestName:
    @pytest.mark.parametrize(
        ("name", "stored"),
        [
            ("たろう", "たろう"),
            ("  たろう  ", "たろう"),
            ("　たろう　", "たろう"),
            # 結合文字の濁点は、1文字の「が」にそろえる(NFC)
            ("が", "が"),
            ("あ" * 20, "あ" * 20),
            # 長さはバイト数ではなく文字数(コードポイント)で数える
            ("👍" * 20, "👍" * 20),
            ("山田 太郎", "山田 太郎"),
        ],
    )
    def test_name_is_normalized(
        self, client: TestClient, entry: GroupEntry, db: Session, name: str, stored: str
    ) -> None:
        response = start(client, entry, name)
        assert response.status_code == 201, response.text
        assert response.json() == {"state": "registered", "name": stored}
        assert db.scalar(select(Resident.name)) == stored

    @pytest.mark.parametrize("name", ["", "   ", "　", "あ" * 21, "  " + "あ" * 21 + "  "])
    def test_invalid_name_is_rejected(
        self, client: TestClient, entry: GroupEntry, db: Session, name: str
    ) -> None:
        response = start(client, entry, name)
        assert response.status_code == 422
        assert response.json() == {"error": {"code": "validation_error"}}
        assert count(db, Resident) == 0
        assert DEVICE_COOKIE not in client.cookies

    @pytest.mark.parametrize("body", [{}, {"code": "abc123"}, {"name": 1, "code": "abc123"}])
    def test_malformed_body_is_rejected(
        self, client: TestClient, entry: GroupEntry, body: dict
    ) -> None:
        response = client.post(f"/api/entries/{entry.entry_token}/resident", json=body)
        assert response.status_code == 422

    def test_invalid_name_is_not_counted_as_a_wrong_code(
        self, client: TestClient, entry: GroupEntry, factory: Factory, group: CareGroup
    ) -> None:
        # 名前の誤りは、コードを確かめる前に返す。コードが誤っていても入力ミスに数えない
        assert start(client, entry, "", code="zzzzzz").status_code == 422
        assert factory.entry(group).failed_attempts == 0

    @pytest.mark.parametrize(
        ("first", "second"),
        [("たろう", "太郎"), ("たろう", "タロウ"), ("Hana", "hana"), ("はな", "ばな")],
    )
    def test_different_spellings_are_different_names(
        self, new_client: Callable[[], TestClient], entry: GroupEntry, first: str, second: str
    ) -> None:
        # 既定の照合順序では同じとみなされる組み合わせも、別の名前として登録できる(R10)
        assert start(new_client(), entry, first).status_code == 201
        assert start(new_client(), entry, second).status_code == 201

    def test_same_name_in_another_group_is_registered(
        self, new_client: Callable[[], TestClient], entry: GroupEntry, factory: Factory
    ) -> None:
        other = factory.entry(factory.group(factory.admin(), name="よそのグループ"))
        assert start(new_client(), entry, "たろう").status_code == 201
        assert start(new_client(), other, "たろう").status_code == 201


class TestRegister:
    def test_creates_resident_and_remembers_the_device(
        self, client: TestClient, entry: GroupEntry, group: CareGroup, db: Session
    ) -> None:
        response = start(client, entry, "たろう")
        assert response.status_code == 201

        resident = db.scalar(select(Resident))
        assert resident.group_id == group.id
        device = db.scalar(select(Device))
        assert device.resident_id == resident.id
        assert device.last_entry_id == entry.id
        assert device.expires_at is None

        assert client.get("/api/device").json() == {"state": "registered", "name": "たろう"}

    def test_cookie_is_httponly_lax_and_lasts_400_days(
        self, client: TestClient, entry: GroupEntry
    ) -> None:
        header = device_cookie_header(start(client, entry, "たろう"))
        assert "httponly" in header
        assert "samesite=lax" in header
        assert f"max-age={MAX_AGE_400_DAYS}" in header
        assert "path=/" in header
        assert "secure" not in header

    def test_cookie_is_secure_when_configured(
        self, client: TestClient, entry: GroupEntry, settings
    ) -> None:
        settings.cookie_secure = True
        assert "secure" in device_cookie_header(start(client, entry, "たろう"))

    def test_only_the_hash_of_the_token_is_stored(
        self, client: TestClient, entry: GroupEntry, db: Session
    ) -> None:
        start(client, entry, "たろう")
        token = client.cookies[DEVICE_COOKIE]
        stored = db.scalar(select(Device.token_hash))
        assert stored != token
        assert len(stored) == 64

    def test_same_name_becomes_a_request_and_no_new_resident(
        self, new_client: Callable[[], TestClient], entry: GroupEntry, db: Session
    ) -> None:
        first, second = new_client(), new_client()
        assert start(first, entry, "たろう").status_code == 201

        response = start(second, entry, "たろう")
        assert response.status_code == 202
        # 確認待ちの応答には、既存の利用者の情報を含めない(FR-030)
        assert response.json() == {"state": "pending"}
        assert "httponly" in device_cookie_header(response)

        assert count(db, Resident) == 1
        assert count(db, NameRequest) == 1
        request = db.scalar(select(NameRequest))
        assert request.status == "pending"
        # 承認されるまで、既存の利用者として使えない(SC-007)
        assert second.get("/api/device").json() == {"state": "pending"}

    def test_registered_device_is_busy(
        self, client: TestClient, entry: GroupEntry, db: Session
    ) -> None:
        assert start(client, entry, "たろう").status_code == 201
        response = start(client, entry, "はなこ")
        assert response.status_code == 409
        assert response.json() == {"error": {"code": "device_busy"}}
        assert count(db, Resident) == 1

    def test_pending_device_is_busy(
        self, new_client: Callable[[], TestClient], entry: GroupEntry, db: Session
    ) -> None:
        first, second = new_client(), new_client()
        start(first, entry, "たろう")
        assert start(second, entry, "たろう").status_code == 202

        # 同じ名前を重ねても別の名前でも、未処理の申請は1件のまま
        for name in ("たろう", "はなこ"):
            response = start(second, entry, name)
            assert response.status_code == 409
            assert response.json() == {"error": {"code": "device_busy"}}
        assert count(db, NameRequest) == 1
        assert count(db, Resident) == 1

    def test_busy_device_is_not_counted_as_a_wrong_code(
        self, client: TestClient, entry: GroupEntry, factory: Factory, group: CareGroup
    ) -> None:
        start(client, entry, "たろう")
        assert start(client, entry, "はなこ", code="zzzzzz").status_code == 409
        assert factory.entry(group).failed_attempts == 0


class TestNotWhileLoggedInAsAdmin:
    """管理者としてログイン中のブラウザでは、利用者として始められない(FR-044、R19)。"""

    def test_logged_in_admin_cannot_start(
        self, client: TestClient, entry: GroupEntry, factory: Factory, db: Session
    ) -> None:
        factory.login(client, factory.admin())
        response = start(client, entry, "はなこ")
        assert response.status_code == 409
        assert response.json() == {"error": {"code": "admin_logged_in"}}
        assert DEVICE_COOKIE not in client.cookies
        assert count(db, Resident) == 0
        assert count(db, Device) == 0

    def test_is_not_counted_as_a_wrong_code(
        self, client: TestClient, entry: GroupEntry, factory: Factory, group: CareGroup
    ) -> None:
        factory.login(client, factory.admin())
        for _ in range(6):
            start(client, entry, "はなこ", code="zzzzzz")
        assert factory.entry(group).failed_attempts == 0

    def test_can_start_after_logging_out(
        self, client: TestClient, entry: GroupEntry, factory: Factory
    ) -> None:
        factory.login(client, factory.admin())
        assert client.post("/api/auth/logout").status_code == 204
        assert start(client, entry, "はなこ").status_code == 201


class TestDeviceState:
    def test_none_without_cookie(self, client: TestClient) -> None:
        response = client.get("/api/device")
        assert response.status_code == 200
        assert response.json() == {"state": "none"}

    def test_none_with_unknown_cookie(self, client: TestClient) -> None:
        client.cookies.set(DEVICE_COOKIE, "unknown-token")
        assert client.get("/api/device").json() == {"state": "none"}

    def test_unregistered_points_to_the_last_entry(
        self, client: TestClient, factory: Factory, group: CareGroup, entry: GroupEntry
    ) -> None:
        factory.use_device(client, factory.device(group))
        assert client.get("/api/device").json() == {
            "state": "unregistered",
            "entry_token": entry.entry_token,
        }

    def test_unregistered_device_can_register_and_keeps_its_token(
        self, client: TestClient, factory: Factory, group: CareGroup, entry: GroupEntry, db: Session
    ) -> None:
        info = factory.device(group)
        factory.use_device(client, info)
        response = start(client, entry, "たろう")
        assert response.status_code == 201
        assert count(db, Device) == 1
        assert db.scalar(select(Device.resident_id)) is not None
        # 同じ端末を使い続けるので、トークンを発行し直さない
        assert device_cookie_header(response).startswith(f"{DEVICE_COOKIE}={info.token};".lower())


class TestTouch:
    def test_extends_cookie_and_updates_last_seen(
        self,
        client: TestClient,
        entry: GroupEntry,
        db: Session,
        frozen_clock: FrozenClock,
    ) -> None:
        start(client, entry, "たろう")
        now = frozen_clock.advance(days=30)

        response = client.post("/api/device/touch")
        assert response.status_code == 204
        assert max_age(response) == MAX_AGE_400_DAYS
        assert "httponly" in device_cookie_header(response)
        assert db.scalar(select(Device.last_seen_at)) == now

    def test_requires_a_device(self, client: TestClient) -> None:
        response = client.post("/api/device/touch")
        assert response.status_code == 401
        assert response.json() == {"error": {"code": "device_not_found"}}


class TestSwitch:
    def test_unregisters_the_device_and_keeps_the_resident(
        self, client: TestClient, entry: GroupEntry, db: Session
    ) -> None:
        start(client, entry, "たろう")

        response = client.post("/api/device/switch")
        assert response.status_code == 200
        assert response.json() == {"entry_token": entry.entry_token}

        assert db.scalar(select(Device.resident_id)) is None
        assert db.scalar(select(Resident.name)) == "たろう"
        assert client.get("/api/device").json() == {
            "state": "unregistered",
            "entry_token": entry.entry_token,
        }

    def test_another_resident_can_start_on_the_same_device(
        self, client: TestClient, entry: GroupEntry, db: Session
    ) -> None:
        start(client, entry, "たろう")
        client.post("/api/device/switch")

        assert start(client, entry, "はなこ").status_code == 201
        assert client.get("/api/device").json() == {"state": "registered", "name": "はなこ"}
        assert count(db, Resident) == 2
        assert count(db, Device) == 1

    def test_coming_back_with_the_same_name_needs_confirmation(
        self, client: TestClient, entry: GroupEntry
    ) -> None:
        # 切り替えの後に同じ名前で戻る場合も、同名の確認に進む(spec のエッジケース)
        start(client, entry, "たろう")
        client.post("/api/device/switch")
        assert start(client, entry, "たろう").status_code == 202

    def test_switch_without_registration_still_succeeds(
        self, client: TestClient, factory: Factory, group: CareGroup, entry: GroupEntry
    ) -> None:
        factory.use_device(client, factory.device(group))
        response = client.post("/api/device/switch")
        assert response.status_code == 200
        assert response.json() == {"entry_token": entry.entry_token}

    def test_requires_a_device(self, client: TestClient) -> None:
        response = client.post("/api/device/switch")
        assert response.status_code == 401
        assert response.json() == {"error": {"code": "device_not_found"}}


class TestDeviceTtl:
    """展示用の端末の有効期間(FR-019、US2 の受け入れシナリオ7)。"""

    @pytest.fixture(autouse=True)
    def _ttl(self, settings) -> None:
        settings.device_ttl_minutes = 30

    def test_expires_after_the_period(
        self, client: TestClient, entry: GroupEntry, db: Session, frozen_clock: FrozenClock
    ) -> None:
        response = start(client, entry, "たろう")
        assert response.status_code == 201
        assert max_age(response) == 30 * 60
        assert db.scalar(select(Device.expires_at)) == frozen_clock.now + timedelta(minutes=30)

        frozen_clock.advance(minutes=29, seconds=59)
        assert client.get("/api/device").json()["state"] == "registered"

        frozen_clock.advance(seconds=1)
        assert client.get("/api/device").json() == {"state": "none"}
        for path in ("/api/device/touch", "/api/device/switch"):
            response = client.post(path)
            assert response.status_code == 401
            assert response.json() == {"error": {"code": "device_not_found"}}

    def test_touch_does_not_extend_the_period(
        self, client: TestClient, entry: GroupEntry, db: Session, frozen_clock: FrozenClock
    ) -> None:
        start(client, entry, "たろう")
        expires_at = db.scalar(select(Device.expires_at))

        for _ in range(5):
            frozen_clock.advance(minutes=5)
            response = client.post("/api/device/touch")
            assert response.status_code == 204
        # Cookie の期限は、残りの期間を超えない
        assert max_age(response) == 5 * 60

        db.expire_all()
        assert db.scalar(select(Device.expires_at)) == expires_at
        frozen_clock.advance(minutes=5)
        assert client.get("/api/device").json() == {"state": "none"}

    def test_pending_device_also_expires(
        self, new_client: Callable[[], TestClient], entry: GroupEntry, frozen_clock: FrozenClock
    ) -> None:
        first, second = new_client(), new_client()
        start(first, entry, "たろう")
        response = start(second, entry, "たろう")
        assert response.status_code == 202
        assert max_age(response) == 30 * 60

        frozen_clock.advance(minutes=30)
        assert second.get("/api/device").json() == {"state": "none"}

    def test_expired_device_starts_as_a_new_device(
        self, client: TestClient, entry: GroupEntry, db: Session, frozen_clock: FrozenClock
    ) -> None:
        start(client, entry, "たろう")
        old_token = client.cookies[DEVICE_COOKIE]
        frozen_clock.advance(minutes=31)

        # 期限切れの端末は登録済みでも device_busy にならず、新しい端末として始まる
        response = start(client, entry, "はなこ")
        assert response.status_code == 201
        assert max_age(response) == 30 * 60
        assert client.cookies[DEVICE_COOKIE] != old_token
        assert count(db, Device) == 2
        assert client.get("/api/device").json() == {"state": "registered", "name": "はなこ"}

    def test_reused_device_keeps_its_original_period(
        self, client: TestClient, entry: GroupEntry, db: Session, frozen_clock: FrozenClock
    ) -> None:
        # 切り替えて別の名前で始めても、端末の期間は最初の登録から数える
        start(client, entry, "たろう")
        expires_at = db.scalar(select(Device.expires_at))
        frozen_clock.advance(minutes=20)
        client.post("/api/device/switch")

        response = start(client, entry, "はなこ")
        assert response.status_code == 201
        assert max_age(response) == 10 * 60
        db.expire_all()
        assert db.scalar(select(Device.expires_at)) == expires_at


class TestNoDeviceTtl:
    def test_device_never_expires_without_the_setting(
        self, client: TestClient, entry: GroupEntry, db: Session, frozen_clock: FrozenClock
    ) -> None:
        start(client, entry, "たろう")
        assert db.scalar(select(Device.expires_at)) is None

        frozen_clock.advance(days=399)
        assert client.get("/api/device").json() == {"state": "registered", "name": "たろう"}
        assert client.post("/api/device/touch").status_code == 204
