"""試験の共通の土台。

- 専用の DB(名前が `_test` で終わるもの)にだけ接続する。デモのデータを誤って消さないため。
- 試験ごとに全テーブルを空にする。同時操作を別々の Session で確かめるので、
  1つのトランザクションで包んで戻す方式は使わない。
- 現在時刻は `frozen_clock` で差し替え、期限を実時間を待たずに確かめる。
"""

import os
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import datetime, timedelta

import pytest
from alembic.config import Config
from argon2 import PasswordHasher
from fastapi.testclient import TestClient
from sqlalchemy import make_url, text
from sqlalchemy.orm import Session, sessionmaker

from alembic import command
from app import clock, security
from app.config import get_settings
from app.db import get_db, make_engine
from app.deps import ADMIN_COOKIE, DEVICE_COOKIE
from app.main import app
from app.models import (
    Admin,
    AdminSession,
    CareGroup,
    Device,
    GroupEntry,
    JoinRequest,
    Membership,
    NameRequest,
    Resident,
)

TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL", "")
PASSWORD = "password123"

# 外部キーの依存の逆順。子のテーブルから消す
TABLES = (
    "name_requests",
    "devices",
    "residents",
    "join_requests",
    "memberships",
    "group_entries",
    "admin_sessions",
    "care_groups",
    "admins",
)


def pytest_configure(config: pytest.Config) -> None:
    database = make_url(TEST_DATABASE_URL).database if TEST_DATABASE_URL else ""
    if not database or not database.endswith("_test"):
        pytest.exit(
            "TEST_DATABASE_URL に、名前が _test で終わる試験専用の DB を指定してください。"
            "試験は全テーブルを空にするので、それ以外の DB では始めません。",
            returncode=2,
        )
    # 本番の既定値のままでは1回のハッシュに時間がかかり、管理者を何百人も作る試験が遅くなる。
    # 試験で確かめたいのはハッシュで保存することなので、計算量だけを下げる
    security._hasher = PasswordHasher(time_cost=1, memory_cost=8, parallelism=1)
    security._dummy_hash = security._hasher.hash("dummy")


engine = make_engine(TEST_DATABASE_URL) if TEST_DATABASE_URL else None
TestSession = sessionmaker(bind=engine, expire_on_commit=False)


def _override_get_db() -> Iterator[Session]:
    with TestSession() as session:
        yield session


@pytest.fixture(scope="session", autouse=True)
def _migrated() -> None:
    cfg = Config(os.path.join(os.path.dirname(__file__), "..", "alembic.ini"))
    cfg.attributes["database_url"] = TEST_DATABASE_URL
    command.upgrade(cfg, "head")
    app.dependency_overrides[get_db] = _override_get_db


@pytest.fixture(autouse=True)
def _clean_tables(_migrated: None) -> Iterator[None]:
    with engine.begin() as conn:
        conn.execute(text("SET FOREIGN_KEY_CHECKS = 0"))
        for table in TABLES:
            conn.execute(text(f"DELETE FROM {table}"))
        conn.execute(text("SET FOREIGN_KEY_CHECKS = 1"))
    yield


@pytest.fixture
def db() -> Iterator[Session]:
    """試験から DB を直接確かめるための Session。"""
    with TestSession() as session:
        yield session


class FrozenClock:
    """差し替えた現在時刻を進める。"""

    def __init__(self, start: datetime) -> None:
        self.now = start
        clock.set_override(start)

    def advance(self, **delta: float) -> datetime:
        self.now = self.now + timedelta(**delta)
        clock.set_override(self.now)
        return self.now


@pytest.fixture
def frozen_clock() -> Iterator[FrozenClock]:
    clock.set_override(None)
    yield FrozenClock(clock.utcnow())
    clock.set_override(None)


# 試験が前提にする設定。コンテナの環境変数は、展示の手順で `.env` に
# `DEVICE_TTL_MINUTES=30` などを入れることがあり、そのまま使うと結果が環境で変わるため、
# 試験ごとにこの値から始める
TEST_SETTINGS = {
    "app_base_url": "http://localhost:3000",
    "cookie_secure": False,
    "device_ttl_minutes": None,
}


@pytest.fixture(autouse=True)
def _default_settings() -> Iterator[None]:
    """各試験を `TEST_SETTINGS` の設定で始め、試験の後で元に戻す。"""
    current = get_settings()
    saved = {key: getattr(current, key) for key in TEST_SETTINGS}
    for key, value in TEST_SETTINGS.items():
        setattr(current, key, value)
    yield
    for key, value in saved.items():
        setattr(current, key, value)


@pytest.fixture
def settings(_default_settings: None) -> Iterator:
    """設定を書き換える。試験の後で元に戻す。

    `TEST_SETTINGS` を当てた後の値から書き換えるよう、`_default_settings` の後に作る。
    """
    current = get_settings()
    saved = current.model_dump()
    yield current
    for key, value in saved.items():
        setattr(current, key, value)


@pytest.fixture
def new_client() -> Iterator[Callable[[], TestClient]]:
    """別々の Cookie を持つクライアントを作る。管理者や端末ごとに1つ使う。"""
    clients: list[TestClient] = []

    def make() -> TestClient:
        c = TestClient(app)
        clients.append(c)
        return c

    yield make
    for c in clients:
        c.close()


@pytest.fixture
def client(new_client: Callable[[], TestClient]) -> TestClient:
    return new_client()


@dataclass
class DeviceInfo:
    device: Device
    token: str


class Factory:
    """試験のデータを DB に直接作る。

    API を経由しないので、作る手順が別のストーリーの API に依存しない。
    """

    def __init__(self) -> None:
        self._seq = 0

    def _next(self) -> int:
        self._seq += 1
        return self._seq

    def admin(
        self, email: str | None = None, password: str = PASSWORD, name: str | None = None
    ) -> Admin:
        n = self._next()
        with TestSession() as s:
            admin = Admin(
                email=email or f"admin{n}@example.com",
                name=name or f"管理者{n}",
                password_hash=security.hash_password(password),
            )
            s.add(admin)
            s.commit()
            return admin

    def group(self, owner: Admin, name: str = "ひだまり") -> CareGroup:
        """グループ、オーナーの所属、入口2行を作る(利用者用はコードあり)。"""
        with TestSession() as s:
            group = CareGroup(name=name)
            s.add(group)
            s.flush()
            s.add(Membership(group_id=group.id, admin_id=owner.id, role="owner"))
            s.add(
                GroupEntry(
                    group_id=group.id,
                    kind="resident",
                    entry_token=security.new_entry_token(),
                    code=security.new_code(),
                    code_issued_at=clock.utcnow(),
                )
            )
            s.add(
                GroupEntry(
                    group_id=group.id, kind="admin", entry_token=security.new_entry_token()
                )
            )
            s.commit()
            return group

    def entry(self, group: CareGroup, kind: str = "resident") -> GroupEntry:
        with TestSession() as s:
            return s.query(GroupEntry).filter_by(group_id=group.id, kind=kind).one()

    def update_entry(self, group: CareGroup, kind: str = "resident", **values: object) -> None:
        with TestSession() as s:
            entry = s.query(GroupEntry).filter_by(group_id=group.id, kind=kind).one()
            for key, value in values.items():
                setattr(entry, key, value)
            s.commit()

    def issue_admin_code(self, group: CareGroup, code: str = "adm123") -> GroupEntry:
        """管理者用のコードを発行した状態にする(30分の期限つき)。"""
        now = clock.utcnow()
        self.update_entry(
            group,
            "admin",
            code=code,
            code_issued_at=now,
            expires_at=now + timedelta(minutes=30),
            failed_attempts=0,
            disabled_reason=None,
        )
        return self.entry(group, "admin")

    def membership(self, group: CareGroup, admin: Admin, role: str = "member") -> Membership:
        with TestSession() as s:
            m = Membership(group_id=group.id, admin_id=admin.id, role=role)
            s.add(m)
            s.commit()
            return m

    def join_request(
        self, group: CareGroup, admin: Admin, status: str = "pending"
    ) -> JoinRequest:
        with TestSession() as s:
            r = JoinRequest(group_id=group.id, admin_id=admin.id, status=status)
            s.add(r)
            s.commit()
            return r

    def name_request(
        self, group: CareGroup, resident: Resident, device: "DeviceInfo", status: str = "pending"
    ) -> NameRequest:
        with TestSession() as s:
            r = NameRequest(
                group_id=group.id,
                resident_id=resident.id,
                device_id=device.device.id,
                status=status,
            )
            s.add(r)
            s.commit()
            return r

    def resident(self, group: CareGroup, name: str | None = None) -> Resident:
        with TestSession() as s:
            r = Resident(group_id=group.id, name=name or f"利用者{self._next()}")
            s.add(r)
            s.commit()
            return r

    def device(
        self,
        group: CareGroup,
        resident: Resident | None = None,
        expires_at: datetime | None = None,
    ) -> DeviceInfo:
        token = security.new_token()
        with TestSession() as s:
            entry = s.query(GroupEntry).filter_by(group_id=group.id, kind="resident").one()
            d = Device(
                token_hash=security.hash_token(token),
                resident_id=resident.id if resident else None,
                last_entry_id=entry.id,
                expires_at=expires_at,
            )
            s.add(d)
            s.commit()
            return DeviceInfo(device=d, token=token)

    def login(self, client: TestClient, admin: Admin) -> TestClient:
        """管理者のログイン状態を作り、クライアントに Cookie を付ける。"""
        token = security.new_token()
        with TestSession() as s:
            s.add(
                AdminSession(
                    admin_id=admin.id,
                    token_hash=security.hash_token(token),
                    expires_at=clock.utcnow() + timedelta(days=7),
                )
            )
            s.commit()
        client.cookies.set(ADMIN_COOKIE, token)
        return client

    def use_device(self, client: TestClient, info: DeviceInfo) -> TestClient:
        client.cookies.set(DEVICE_COOKIE, info.token)
        return client


@pytest.fixture
def factory() -> Factory:
    return Factory()
