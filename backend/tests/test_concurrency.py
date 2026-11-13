"""同時操作(FR-018、FR-020、FR-035)。

別々のスレッドから同時に API を呼ぶ。リクエストごとに別の Session(別の DB 接続)に
なるので、行ロックが効いていなければ、回数の取りこぼしや重複が起きる。
"""

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Device, NameRequest, Resident
from tests.conftest import Factory


def run_together(calls: list[Callable[[], int]]) -> list[int]:
    """すべての呼び出しを、できるだけ同時に始める。"""
    barrier = Barrier(len(calls))

    def run(call: Callable[[], int]) -> int:
        barrier.wait(timeout=10)
        return call()

    with ThreadPoolExecutor(max_workers=len(calls)) as pool:
        return list(pool.map(run, calls))


def starter(client: TestClient, token: str, name: str, code: str) -> Callable[[], int]:
    def call() -> int:
        response = client.post(f"/api/entries/{token}/resident", json={"name": name, "code": code})
        return response.status_code

    return call


def count(db: Session, model: type) -> int:
    return db.scalar(select(func.count()).select_from(model))


class TestWrongCodes:
    def test_simultaneous_wrong_codes_are_all_counted(
        self, factory: Factory, new_client: Callable[[], TestClient]
    ) -> None:
        group = factory.group(factory.admin())
        factory.update_entry(group, code="abc123")
        token = factory.entry(group).entry_token

        statuses = run_together(
            [starter(new_client(), token, f"利用者{i}", "zzzzzz") for i in range(4)]
        )

        assert statuses == [400] * 4
        assert factory.entry(group).failed_attempts == 4

    def test_code_is_disabled_exactly_at_the_fifth(
        self, factory: Factory, new_client: Callable[[], TestClient], db: Session
    ) -> None:
        group = factory.group(factory.admin())
        factory.update_entry(group, code="abc123")
        token = factory.entry(group).entry_token

        statuses = run_together(
            [starter(new_client(), token, f"利用者{i}", "zzzzzz") for i in range(8)]
        )

        # 4回目までは誤りの案内、5回目以降は無効の案内になる
        assert sorted(statuses) == [400] * 4 + [409] * 4
        entry = factory.entry(group)
        assert entry.code is None
        assert entry.disabled_reason == "too_many_failures"
        assert entry.failed_attempts == 5
        assert count(db, Resident) == 0


class TestSameName:
    def test_only_one_resident_is_created(
        self, factory: Factory, new_client: Callable[[], TestClient], db: Session
    ) -> None:
        group = factory.group(factory.admin())
        entry = factory.entry(group)

        statuses = run_together(
            [starter(new_client(), entry.entry_token, "たろう", entry.code) for _ in range(6)]
        )

        assert sorted(statuses) == [201] + [202] * 5
        assert count(db, Resident) == 1
        assert count(db, NameRequest) == 5
        # 利用者に結びついた端末は1台だけ(FR-020)
        assert db.scalar(select(func.count()).where(Device.resident_id.is_not(None))) == 1


class TestSameDevice:
    def test_one_device_gets_one_resident_or_request(
        self, factory: Factory, new_client: Callable[[], TestClient], db: Session
    ) -> None:
        group = factory.group(factory.admin())
        entry = factory.entry(group)
        factory.resident(group, "たろう")
        device = factory.device(group)

        # 同じ端末の Cookie を持つ別々の接続から、別々の名前を同時に送る
        names = ["はなこ", "じろう", "たろう", "さくら"]
        clients = [factory.use_device(new_client(), device) for _ in names]
        statuses = run_together(
            [
                starter(client, entry.entry_token, name, entry.code)
                for client, name in zip(clients, names, strict=True)
            ]
        )

        assert sorted(statuses)[1:] == [409] * 3
        assert sorted(statuses)[0] in (201, 202)
        registered = db.scalar(select(func.count()).where(Device.resident_id.is_not(None)))
        assert registered + count(db, NameRequest) == 1
        assert count(db, Device) == 1
        # あらかじめ作った「たろう」のほかに、利用者は多くても1人しか増えない
        assert count(db, Resident) == 1 + registered

    def test_one_device_in_two_groups_at_once(
        self, factory: Factory, new_client: Callable[[], TestClient], db: Session
    ) -> None:
        # 別のグループの入口は別の行なので、入口のロックだけでは同じ端末の重複を防げない
        first = factory.group(factory.admin())
        second = factory.group(factory.admin(), name="よそのグループ")
        device = factory.device(first)

        calls = []
        for i in range(3):
            for group in (first, second):
                entry = factory.entry(group)
                calls.append(
                    starter(
                        factory.use_device(new_client(), device),
                        entry.entry_token,
                        f"利用者{i}",
                        entry.code,
                    )
                )
        statuses = run_together(calls)

        assert sorted(statuses) == [201] + [409] * 5
        assert count(db, Resident) == 1
