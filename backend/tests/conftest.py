"""試験の共通の土台。

- 専用の DB(名前が `_test` で終わるもの)にだけ接続する。デモのデータを誤って消さないため。
- 試験ごとに全テーブルを空にする。同時操作を別々の Session で確かめるので、
  1つのトランザクションで包んで戻す方式は使わない。
- 現在時刻は `frozen_clock` で差し替え、期限を実時間を待たずに確かめる。
"""

import json
import os
import threading
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import datetime, timedelta

import pytest
from alembic.config import Config
from argon2 import PasswordHasher
from fastapi.testclient import TestClient
from httpx import Response
from sqlalchemy import make_url, text
from sqlalchemy.orm import Session, sessionmaker

from alembic import command
from app import clock, security
from app.chat import generation
from app.chat.llm import ChatTurn, FakeChatModel
from app.config import get_settings
from app.db import get_db, make_engine
from app.deps import ADMIN_COOKIE, DEVICE_COOKIE
from app.main import app
from app.models import (
    Admin,
    AdminSession,
    CareGroup,
    Conversation,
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
    "conversation_messages",
    "conversations",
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
    """試験を始める前に、接続先とハッシュの設定を確かめて整える。

    試験は全テーブルを空にするので、名前が `_test` で終わる DB 以外では始めない。
    パスワードのハッシュは計算量を下げる。本番の既定値では、管理者を何百人も作る試験が
    遅くなるためである。確かめたいのはハッシュで保存することなので、計算量は問わない。

    Args:
        config: pytest の設定。
    """
    database = make_url(TEST_DATABASE_URL).database if TEST_DATABASE_URL else ""
    if not database or not database.endswith("_test"):
        pytest.exit(
            "TEST_DATABASE_URL に、名前が _test で終わる試験専用の DB を指定してください。"
            "試験は全テーブルを空にするので、それ以外の DB では始めません。",
            returncode=2,
        )
    security._hasher = PasswordHasher(time_cost=1, memory_cost=8, parallelism=1)
    security._dummy_hash = security._hasher.hash("dummy")


engine = make_engine(TEST_DATABASE_URL) if TEST_DATABASE_URL else None
TestSession = sessionmaker(bind=engine, expire_on_commit=False)


def _override_get_db() -> Iterator[Session]:
    """アプリの `get_db` の代わりに、試験用の DB の Session を返す。

    Yields:
        試験用の DB の Session。
    """
    with TestSession() as session:
        yield session


@pytest.fixture(scope="session", autouse=True)
def _migrated() -> None:
    """試験用の DB にマイグレーションを当て、アプリの DB の接続先を差し替える。"""
    cfg = Config(os.path.join(os.path.dirname(__file__), "..", "alembic.ini"))
    cfg.attributes["database_url"] = TEST_DATABASE_URL
    command.upgrade(cfg, "head")
    app.dependency_overrides[get_db] = _override_get_db
    # 返事の生成スレッドは get_db を通さずに自分で Session を開くので、別に差し替える(C4)
    generation.session_factory = TestSession


@pytest.fixture(autouse=True)
def _clean_tables(_migrated: None) -> Iterator[None]:
    """試験ごとに全テーブルを空にする。

    同時操作を別々の Session で確かめるので、トランザクションで包んで戻す方式は使わない。

    Args:
        _migrated: マイグレーションの後に行うための依存。

    Yields:
        なし。
    """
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
        """現在時刻を `start` に固定する。

        Args:
            start: 固定する時刻。
        """
        self.now = start
        clock.set_override(start)

    def advance(self, **delta: float) -> datetime:
        """固定した現在時刻を進める。

        Args:
            **delta: `timedelta` に渡す進める量(例: `minutes=31`)。

        Returns:
            進めた後の時刻。
        """
        self.now = self.now + timedelta(**delta)
        clock.set_override(self.now)
        return self.now


@pytest.fixture
def frozen_clock() -> Iterator[FrozenClock]:
    """現在時刻を固定する。試験の後で固定を外す。

    Yields:
        時刻を進めるための `FrozenClock`。
    """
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
    "llm_backend": "fake",
    "llm_max_parallel": 3,
    "llm_fake_delay_ms": 0,
    "conversation_idle_minutes": 10,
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
        """新しいクライアントを作る。

        Returns:
            Cookie を持たないクライアント。
        """
        c = TestClient(app)
        clients.append(c)
        return c

    yield make
    for c in clients:
        c.close()


@pytest.fixture
def client(new_client: Callable[[], TestClient]) -> TestClient:
    """Cookie を持たないクライアントを1つ返す。

    Args:
        new_client: クライアントを作る関数。

    Returns:
        クライアント。
    """
    return new_client()


@dataclass
class DeviceInfo:
    """試験で作った端末と、その Cookie に入れるトークン。

    Attributes:
        device: 端末の行。
        token: 端末の Cookie の値。DB にはハッシュだけを保存するので、ここで持つ。
    """

    device: Device
    token: str


class Factory:
    """試験のデータを DB に直接作る。

    API を経由しないので、作る手順が別のストーリーの API に依存しない。
    """

    def __init__(self) -> None:
        """連番を0から始める。"""
        self._seq = 0

    def _next(self) -> int:
        """次の連番を返す。メールアドレスや名前を重ならないようにするため。

        Returns:
            1から始まる連番。
        """
        self._seq += 1
        return self._seq

    def admin(
        self, email: str | None = None, password: str = PASSWORD, name: str | None = None
    ) -> Admin:
        """管理者を作る。

        Args:
            email: メールアドレス。省略すると連番で作る。
            password: パスワード。
            name: 名前。省略すると連番で作る。

        Returns:
            作った管理者。
        """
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
        """グループの入口を返す。

        Args:
            group: グループ。
            kind: 入口の種別。

        Returns:
            入口の行。
        """
        with TestSession() as s:
            return s.query(GroupEntry).filter_by(group_id=group.id, kind=kind).one()

    def update_entry(self, group: CareGroup, kind: str = "resident", **values: object) -> None:
        """入口の列を書き換える。期限切れや無効の状態を直接作るため。

        Args:
            group: グループ。
            kind: 入口の種別。
            **values: 書き換える列と値。
        """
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
        """管理者をグループに所属させる。

        Args:
            group: グループ。
            admin: 管理者。
            role: 役割。

        Returns:
            作った所属。
        """
        with TestSession() as s:
            m = Membership(group_id=group.id, admin_id=admin.id, role=role)
            s.add(m)
            s.commit()
            return m

    def join_request(
        self, group: CareGroup, admin: Admin, status: str = "pending"
    ) -> JoinRequest:
        """参加申請を作る。

        Args:
            group: 申請先のグループ。
            admin: 申請する管理者。
            status: 申請の状態。

        Returns:
            作った参加申請。
        """
        with TestSession() as s:
            r = JoinRequest(group_id=group.id, admin_id=admin.id, status=status)
            s.add(r)
            s.commit()
            return r

    def name_request(
        self, group: CareGroup, resident: Resident, device: "DeviceInfo", status: str = "pending"
    ) -> NameRequest:
        """同名の申請を作る。

        Args:
            group: グループ。
            resident: 申請の対象の利用者。
            device: 申請した端末。
            status: 申請の状態。

        Returns:
            作った同名の申請。
        """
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
        """利用者を作る。

        Args:
            group: 所属するグループ。
            name: ユーザー名。省略すると連番で作る。

        Returns:
            作った利用者。
        """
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
        """端末を作る。最後に使った入口は、グループの利用者用の入口にする。

        Args:
            group: グループ。
            resident: 結びつける利用者。None なら未登録の端末。
            expires_at: 端末の有効期限。None なら期限なし。

        Returns:
            端末とトークン。
        """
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

    def ended_conversation(self, resident: Resident) -> Conversation:
        """終わった会話を作る。

        開いた会話を残すと、利用者側の API の結果(会話を始める、送る)が変わるので、
        閲覧の試験に使う会話は終わった状態で作る。

        Args:
            resident: 会話した利用者。

        Returns:
            作った会話。
        """
        now = clock.utcnow()
        with TestSession() as s:
            c = Conversation(
                resident_id=resident.id,
                started_at=now,
                last_activity_at=now,
                ended_at=now,
                end_reason="resident",
            )
            s.add(c)
            s.commit()
            return c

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
        """クライアントに端末の Cookie を付ける。

        Args:
            client: クライアント。
            info: 端末とトークン。

        Returns:
            Cookie を付けたクライアント。
        """
        client.cookies.set(DEVICE_COOKIE, info.token)
        return client


class RecordingFakeModel(FakeChatModel):
    """推論に渡された発言を記録する fake。履歴の組み立てを確かめるため。

    Attributes:
        calls: 呼ばれるたびに、渡された発言の一覧を足す。
        gate: 設定すると、返事を返す前にこのイベントが立つまで待つ。同時に送る試験で、
            返事を作っている状態を時間に頼らずに作るため。
    """

    def __init__(self) -> None:
        """既定の返事で作る。"""
        super().__init__()
        self.calls: list[list[ChatTurn]] = []
        self.gate: threading.Event | None = None
        self.started = threading.Semaphore(0)

    def stream(self, messages: list[ChatTurn]) -> Iterator[str]:
        """記録してから、決まった返事を返す。"""
        self.calls.append(messages)
        self.started.release()
        if self.gate is not None:
            self.gate.wait(timeout=10)
        yield from super().stream(messages)


@pytest.fixture
def fake_llm(monkeypatch: pytest.MonkeyPatch) -> RecordingFakeModel:
    """返事の生成を fake にする。試験から返事や失敗のしかたを書き換えられる(C11)。"""
    model = RecordingFakeModel()
    monkeypatch.setattr(generation, "get_chat_model", lambda: model)
    return model


@pytest.fixture(autouse=True)
def _wait_generations() -> Iterator[None]:
    """試験の終わりに、残っている生成スレッドを待つ。

    次の試験がテーブルを空にしている最中に、前の試験の生成スレッドが書き込まないようにする。
    """
    yield
    wait_generations()


def wait_generations(timeout: float = 10) -> None:
    """動いている生成スレッドがすべて終わるまで待つ。時間に頼った待ち合わせをしないため。

    Args:
        timeout: スレッドごとに待つ上限(秒)。
    """
    for thread in threading.enumerate():
        if thread.name.startswith("generation-"):
            thread.join(timeout)


def chat_events(response: Response) -> list[dict]:
    """NDJSON の応答を、イベントの一覧にする。

    Args:
        response: 送信の応答。

    Returns:
        1行ずつ読んだイベント。
    """
    return [json.loads(line) for line in response.text.splitlines() if line.strip()]


def resident_client(
    factory: "Factory", new_client: Callable[[], TestClient], name: str = "たろう"
) -> tuple[TestClient, Resident, CareGroup]:
    """利用者として登録済みの端末の Cookie を持つクライアントを作る。

    Args:
        factory: 試験のデータを作る。
        new_client: クライアントを作る関数。
        name: 利用者の名前。

    Returns:
        クライアント、利用者、グループ。
    """
    owner = factory.admin()
    group = factory.group(owner)
    resident = factory.resident(group, name)
    client = factory.use_device(new_client(), factory.device(group, resident))
    return client, resident, group


@pytest.fixture
def factory() -> Factory:
    """試験のデータを作る `Factory` を返す。

    Returns:
        新しい `Factory`。
    """
    return Factory()
