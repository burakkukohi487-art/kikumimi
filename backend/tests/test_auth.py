"""管理者の登録、ログイン、ログアウト(US1、FR-001〜006)。"""

import hashlib

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.deps import ADMIN_COOKIE
from app.models import Admin, AdminSession
from tests.conftest import PASSWORD, FrozenClock


def register(
    client: TestClient,
    email: str = "taro@example.com",
    password: str = PASSWORD,
    name: str = "たろう",
):
    return client.post(
        "/api/auth/register", json={"name": name, "email": email, "password": password}
    )


def login(client: TestClient, email: str = "taro@example.com", password: str = PASSWORD):
    return client.post("/api/auth/login", json={"email": email, "password": password})


def set_cookie_header(response) -> str:
    headers = response.headers.get_list("set-cookie")
    return next(h for h in headers if h.startswith(f"{ADMIN_COOKIE}="))


class TestRegister:
    def test_creates_account_and_logs_in(self, client: TestClient) -> None:
        response = register(client)
        assert response.status_code == 201
        assert response.json()["email"] == "taro@example.com"
        assert response.json()["name"] == "たろう"

        me = client.get("/api/auth/me")
        assert me.status_code == 200
        assert me.json() == response.json()

    def test_name_is_normalized_and_trimmed(self, client: TestClient, db: Session) -> None:
        # 「か」+ 濁点の結合文字は、合成済みの「が」にそろえる。全角の空白も取り除く
        response = register(client, name="　がくさん ")
        assert response.status_code == 201
        assert response.json()["name"] == "がくさん"
        assert db.scalar(select(Admin.name)) == "がくさん"

    @pytest.mark.parametrize(
        ("name", "status"),
        [("", 422), ("　 ", 422), ("あ" * 20, 201), ("あ" * 21, 422)],
    )
    def test_name_length(self, client: TestClient, name: str, status: int) -> None:
        assert register(client, name=name).status_code == status

    def test_name_is_required(self, client: TestClient) -> None:
        response = client.post(
            "/api/auth/register", json={"email": "taro@example.com", "password": PASSWORD}
        )
        assert response.status_code == 422

    def test_same_name_with_different_email_is_allowed(self, new_client) -> None:
        # 名前は重複を許し、見分けはメールアドレスで行う(FR-043)
        assert register(new_client(), email="taro1@example.com").status_code == 201
        assert register(new_client(), email="taro2@example.com").status_code == 201

    def test_cookie_is_httponly_lax_and_lasts_seven_days(self, client: TestClient) -> None:
        header = set_cookie_header(register(client)).lower()
        assert "httponly" in header
        assert "samesite=lax" in header
        assert "max-age=604800" in header
        assert "path=/" in header
        # 開発と展示会の LAN では HTTP なので Secure を付けない(R12)
        assert "secure" not in header

    def test_cookie_is_secure_when_configured(self, client: TestClient, settings) -> None:
        settings.cookie_secure = True
        header = set_cookie_header(register(client)).lower()
        assert "secure" in header

    def test_email_is_lowercased(self, client: TestClient) -> None:
        response = register(client, email="Taro.Yamada@Example.COM")
        assert response.status_code == 201
        assert response.json()["email"] == "taro.yamada@example.com"

    def test_duplicate_email_is_rejected_even_with_different_case(
        self, new_client
    ) -> None:
        assert register(new_client(), email="taro@example.com").status_code == 201
        response = register(new_client(), email="TARO@example.com")
        assert response.status_code == 409
        assert response.json() == {"error": {"code": "email_taken"}}

    @pytest.mark.parametrize(
        "email",
        ["not-an-email", "taro@", "@example.com", "taro example@example.com", ""],
    )
    def test_invalid_email_is_rejected(self, client: TestClient, email: str) -> None:
        response = register(client, email=email)
        assert response.status_code == 422
        assert response.json() == {"error": {"code": "validation_error"}}

    def test_email_longer_than_254_is_rejected(self, client: TestClient) -> None:
        local = "a" * 64
        domain = ".".join(["b" * 60] * 3) + ".example.com"  # 合計で254文字を超える
        email = f"{local}@{domain}"
        assert len(email) > 254
        assert register(client, email=email).status_code == 422

    @pytest.mark.parametrize(("length", "status"), [(7, 422), (8, 201), (128, 201), (129, 422)])
    def test_password_length(self, client: TestClient, length: int, status: int) -> None:
        assert register(client, password="p" * length).status_code == status

    def test_only_hashes_are_stored(self, client: TestClient, db: Session) -> None:
        response = register(client)
        token = client.cookies.get(ADMIN_COOKIE)

        admin = db.scalar(select(Admin))
        assert admin.password_hash != PASSWORD
        assert admin.password_hash.startswith("$argon2id$")

        session = db.scalar(select(AdminSession))
        assert session.token_hash == hashlib.sha256(token.encode()).hexdigest()
        assert session.admin_id == response.json()["id"]

    @pytest.mark.parametrize(
        ("content", "content_type"),
        [
            ("email=taro%40example.com&password=password123", "application/x-www-form-urlencoded"),
            ('{"email": "taro@example.com", "password": "password123"}', "text/plain"),
            ('{"email": "taro@example.com", "password": "password123"}', None),
        ],
    )
    def test_non_json_body_is_rejected(
        self, client: TestClient, db: Session, content: str, content_type: str | None
    ) -> None:
        # 他サイトのフォームからの送信を防ぐ(R13)
        headers = {"content-type": content_type} if content_type else {}
        response = client.post("/api/auth/register", content=content, headers=headers)
        assert response.status_code == 422
        assert response.json() == {"error": {"code": "validation_error"}}
        assert db.scalar(select(Admin)) is None


class TestNotWithAResidentDevice:
    """利用者として利用中の端末では、管理者の登録とログインを拒否する(FR-044、R19)。"""

    @pytest.fixture
    def device_client(self, factory, new_client):
        owner = factory.admin(email="owner@example.com")
        group = factory.group(owner)
        resident = factory.resident(group, "はなこ")
        info = factory.device(group, resident)
        return factory.use_device(new_client(), info), group, resident, info

    def test_registered_device_cannot_log_in_or_register(self, device_client) -> None:
        client, *_ = device_client
        for response in (
            login(client, email="owner@example.com"),
            # 認証情報の正誤で応答を変えない
            login(client, email="owner@example.com", password="wrong-password"),
            register(client, email="new@example.com"),
        ):
            assert response.status_code == 409
            assert response.json() == {"error": {"code": "device_in_use"}}
        assert ADMIN_COOKIE not in client.cookies

    def test_pending_device_cannot_log_in(self, factory, new_client) -> None:
        owner = factory.admin(email="owner@example.com")
        group = factory.group(owner)
        resident = factory.resident(group, "はなこ")
        info = factory.device(group)
        factory.name_request(group, resident, info)
        client = factory.use_device(new_client(), info)
        assert login(client, email="owner@example.com").status_code == 409

    def test_can_log_in_after_switching(self, device_client) -> None:
        client, *_ = device_client
        assert client.post("/api/device/switch").status_code == 200
        assert login(client, email="owner@example.com").status_code == 200

    def test_expired_device_does_not_block(
        self, factory, new_client, frozen_clock: FrozenClock
    ) -> None:
        # 有効期間を過ぎた端末は未登録と同じなので、ログインを妨げない(FR-019)
        owner = factory.admin(email="owner@example.com")
        group = factory.group(owner)
        resident = factory.resident(group, "はなこ")
        info = factory.device(group, resident, expires_at=frozen_clock.advance(minutes=0))
        client = factory.use_device(new_client(), info)
        frozen_clock.advance(minutes=1)
        assert login(client, email="owner@example.com").status_code == 200


class TestLogin:
    def test_logs_in_with_correct_password(self, new_client) -> None:
        register(new_client())
        client = new_client()
        response = login(client, email="TARO@example.com")
        assert response.status_code == 200
        assert response.json()["email"] == "taro@example.com"
        assert response.json()["name"] == "たろう"
        assert client.get("/api/auth/me").status_code == 200

    def test_wrong_password_and_unknown_email_look_the_same(self, new_client) -> None:
        register(new_client())
        wrong_password = login(new_client(), password="wrong-password")
        unknown_email = login(new_client(), email="hanako@example.com")
        for response in (wrong_password, unknown_email):
            assert response.status_code == 401
            assert response.json() == {"error": {"code": "invalid_credentials"}}
            assert ADMIN_COOKIE not in response.cookies

    def test_malformed_input_does_not_reveal_anything(self, client: TestClient) -> None:
        response = login(client, email="not-an-email", password="x")
        assert response.status_code == 401
        assert response.json() == {"error": {"code": "invalid_credentials"}}

    def test_multiple_devices_can_log_in_at_once(self, new_client) -> None:
        first = new_client()
        register(first)
        second = new_client()
        login(second)
        assert first.get("/api/auth/me").status_code == 200
        assert second.get("/api/auth/me").status_code == 200


class TestLogout:
    def test_logout_invalidates_the_session_immediately(
        self, client: TestClient, db: Session
    ) -> None:
        register(client)
        token = client.cookies.get(ADMIN_COOKIE)

        response = client.post("/api/auth/logout")
        assert response.status_code == 204
        assert db.scalar(select(AdminSession)) is None

        # Cookie を残していても、サーバー側で無効になっている(FR-006)
        client.cookies.set(ADMIN_COOKIE, token)
        me = client.get("/api/auth/me")
        assert me.status_code == 401
        assert me.json() == {"error": {"code": "not_authenticated"}}

    def test_logout_deletes_the_cookie(self, client: TestClient) -> None:
        register(client)
        response = client.post("/api/auth/logout")
        header = set_cookie_header(response).lower()
        assert 'kikumimi_admin=""' in header or "max-age=0" in header

    def test_logout_of_one_device_keeps_the_other(self, new_client) -> None:
        first = new_client()
        register(first)
        second = new_client()
        login(second)
        first.post("/api/auth/logout")
        assert second.get("/api/auth/me").status_code == 200

    def test_logout_requires_login(self, client: TestClient) -> None:
        response = client.post("/api/auth/logout")
        assert response.status_code == 401


class TestSessionExpiry:
    def test_session_lasts_seven_days(
        self, client: TestClient, frozen_clock: FrozenClock
    ) -> None:
        register(client)
        frozen_clock.advance(days=7, seconds=-1)
        assert client.get("/api/auth/me").status_code == 200

    def test_session_expires_after_seven_days(
        self, client: TestClient, frozen_clock: FrozenClock
    ) -> None:
        register(client)
        frozen_clock.advance(days=7)
        response = client.get("/api/auth/me")
        assert response.status_code == 401
        assert response.json() == {"error": {"code": "not_authenticated"}}

    def test_unknown_token_is_rejected(self, client: TestClient) -> None:
        client.cookies.set(ADMIN_COOKIE, "forged-token")
        assert client.get("/api/auth/me").status_code == 401
