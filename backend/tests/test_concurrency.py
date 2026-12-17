"""同時操作(FR-018、FR-020、FR-035、FR-037)。

別々のスレッドから同時に API を呼ぶ。リクエストごとに別の Session(別の DB 接続)に
なるので、行ロックが効いていなければ、回数の取りこぼしや重複が起きる。
"""

import uuid
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import (
    Device,
    HealthCheck,
    JoinRequest,
    Membership,
    NameRequest,
    Resident,
    Wish,
)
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


def poster(client: TestClient, path: str, **kwargs) -> Callable[[], int]:
    def call() -> int:
        return client.request(kwargs.pop("method", "POST"), path, **kwargs).status_code

    return call


class TestLastOwner:
    def test_two_owners_revoking_each_other_leave_one_owner(
        self, factory: Factory, new_client: Callable[[], TestClient], db: Session
    ) -> None:
        # どちらも「オーナーはもう1人いる」と判断すると、オーナーが0人になる(FR-037)
        first, second = factory.admin(), factory.admin()
        group = factory.group(first)
        factory.membership(group, second, "owner")
        clients = {
            first.id: factory.login(new_client(), first),
            second.id: factory.login(new_client(), second),
        }

        def revoke(by: str, target: str) -> Callable[[], int]:
            path = f"/api/groups/{group.id}/members/{target}/role"
            return poster(clients[by], path, method="PUT", json={"role": "member"})

        statuses = run_together([revoke(first.id, second.id), revoke(second.id, first.id)])

        # 後になったほうは、すでにオーナーではない(403)か、最後のオーナーを守るため(409)に拒否される
        assert sorted(statuses)[0] == 200
        assert sorted(statuses)[1] in (403, 409)
        owners = db.scalar(
            select(func.count())
            .select_from(Membership)
            .where(Membership.group_id == group.id, Membership.role == "owner")
        )
        assert owners == 1

    def test_two_owners_leaving_at_once_leave_one_owner(
        self, factory: Factory, new_client: Callable[[], TestClient], db: Session
    ) -> None:
        first, second = factory.admin(), factory.admin()
        group = factory.group(first)
        factory.membership(group, second, "owner")

        calls = [
            poster(
                factory.login(new_client(), admin),
                f"/api/groups/{group.id}/members/{admin.id}/role",
                method="PUT",
                json={"role": "member"},
            )
            for admin in (first, second)
        ]
        statuses = run_together(calls)

        assert sorted(statuses) == [200, 409]
        owners = db.scalar(
            select(func.count())
            .select_from(Membership)
            .where(Membership.group_id == group.id, Membership.role == "owner")
        )
        assert owners == 1

    def test_two_owners_removing_and_leaving_at_once_leave_one_owner(
        self, factory: Factory, new_client: Callable[[], TestClient], db: Session
    ) -> None:
        # 除外と脱退も、役割の変更と同じロックで数えるので、オーナーが0人にならない(FR-046)
        first, second = factory.admin(), factory.admin()
        group = factory.group(first)
        factory.membership(group, second, "owner")
        statuses = run_together(
            [
                poster(factory.login(new_client(), first), f"/api/groups/{group.id}/leave"),
                poster(
                    factory.login(new_client(), second),
                    f"/api/groups/{group.id}/members/{first.id}",
                    method="DELETE",
                ),
                poster(
                    factory.login(new_client(), first),
                    f"/api/groups/{group.id}/members/{second.id}",
                    method="DELETE",
                ),
            ]
        )
        assert 204 in statuses
        owners = db.scalar(
            select(func.count())
            .select_from(Membership)
            .where(Membership.group_id == group.id, Membership.role == "owner")
        )
        assert owners == 1


class TestJoinRequests:
    def test_only_the_first_decision_takes_effect(
        self, factory: Factory, new_client: Callable[[], TestClient], db: Session
    ) -> None:
        owner = factory.admin()
        group = factory.group(owner)
        applicant = factory.admin()
        request = factory.join_request(group, applicant)
        base = f"/api/groups/{group.id}/join-requests/{request.id}"

        # 同じオーナーの別々の画面から、承認と却下を同時に押す
        actions = ["approve", "reject"] * 3
        statuses = run_together(
            [poster(factory.login(new_client(), owner), f"{base}/{action}") for action in actions]
        )

        assert sorted(statuses) == [200] + [409] * 5
        status = db.scalar(select(JoinRequest.status).where(JoinRequest.id == request.id))
        membership = db.get(Membership, {"group_id": group.id, "admin_id": applicant.id})
        # 結果は承認か却下のどちらか1つに決まり、所属もそれに一致する(FR-026 と同じ考え方)
        assert status in ("approved", "rejected")
        assert (membership is not None) == (status == "approved")

    def test_simultaneous_applications_make_one_request(
        self, factory: Factory, new_client: Callable[[], TestClient], db: Session
    ) -> None:
        group = factory.group(factory.admin())
        entry = factory.issue_admin_code(group)
        applicant = factory.admin()

        statuses = run_together(
            [
                poster(
                    factory.login(new_client(), applicant),
                    f"/api/entries/{entry.entry_token}/join",
                    json={"code": entry.code},
                )
                for _ in range(5)
            ]
        )

        assert statuses == [202] * 5
        assert count(db, JoinRequest) == 1


class TestWishes:
    def test_only_one_admin_marks_a_wish_done(
        self, factory: Factory, new_client: Callable[[], TestClient], db: Session
    ) -> None:
        # 2人の管理者が同じ要望を同時に対応済みにしても、記録される対応者は1人(SC-006)
        owner, member = factory.admin(), factory.admin()
        group = factory.group(owner)
        factory.membership(group, member, "member")
        wish = factory.wish(factory.resident(group, "たろう"))
        path = f"/api/groups/{group.id}/wishes/{wish.id}/done"

        clients = [factory.login(new_client(), admin) for admin in (owner, member) * 2]
        responses: list = []

        def call(client: TestClient) -> Callable[[], int]:
            def run() -> int:
                response = client.post(path)
                responses.append(response)
                return response.status_code

            return run

        statuses = run_together([call(c) for c in clients])

        assert sorted(statuses) == [200, 409, 409, 409]
        assert all(
            r.json() == {"error": {"code": "already_done"}}
            for r in responses
            if r.status_code == 409
        )
        winner = next(r for r in responses if r.status_code == 200).json()["done_by"]["id"]
        assert db.scalar(select(Wish.done_by).where(Wish.id == wish.id)) == winner


class TestNameRequests:
    def test_only_the_first_decision_takes_effect(
        self, factory: Factory, new_client: Callable[[], TestClient], db: Session
    ) -> None:
        # 複数の管理者が、同じ申請の承認と却下を同時に押す(FR-026)
        owner = factory.admin()
        group = factory.group(owner)
        resident = factory.resident(group, "たろう")
        factory.device(group, resident)
        applying = factory.device(group)
        request = factory.name_request(group, resident, applying)
        base = f"/api/groups/{group.id}/name-requests/{request.id}"

        actions = ["approve", "reject"] * 3
        statuses = run_together(
            [poster(factory.login(new_client(), owner), f"{base}/{action}") for action in actions]
        )

        assert sorted(statuses) == [200] + [409] * 5
        status = db.scalar(select(NameRequest.status).where(NameRequest.id == request.id))
        bound = db.scalar(select(Device.id).where(Device.resident_id == resident.id))
        assert status in ("approved", "rejected")
        # 端末の付け替えは、決まった結果と一致する
        assert (bound == applying.device.id) == (status == "approved")

    def test_approving_several_requests_at_once_binds_one_device(
        self, factory: Factory, new_client: Callable[[], TestClient], db: Session
    ) -> None:
        # 同じ利用者への別々の申請を同時に承認しても、結びつく端末は1台だけ(FR-020)
        owner = factory.admin()
        group = factory.group(owner)
        resident = factory.resident(group, "たろう")
        factory.device(group, resident)
        devices = [factory.device(group) for _ in range(5)]
        requests = [factory.name_request(group, resident, device) for device in devices]

        statuses = run_together(
            [
                poster(
                    factory.login(new_client(), owner),
                    f"/api/groups/{group.id}/name-requests/{request.id}/approve",
                )
                for request in requests
            ]
        )

        # 申請は別々なので、どれも承認として受け付ける。最後に処理した端末だけが残る
        assert statuses == [200] * 5
        bound = db.scalars(select(Device.id).where(Device.resident_id == resident.id)).all()
        assert len(bound) == 1
        assert bound[0] in {device.device.id for device in devices}

    def test_withdraw_and_approve_at_once(
        self, factory: Factory, new_client: Callable[[], TestClient], db: Session
    ) -> None:
        owner = factory.admin()
        group = factory.group(owner)
        resident = factory.resident(group, "たろう")
        old = factory.device(group, resident)
        applying = factory.device(group)
        request = factory.name_request(group, resident, applying)

        statuses = run_together(
            [
                poster(
                    factory.login(new_client(), owner),
                    f"/api/groups/{group.id}/name-requests/{request.id}/approve",
                ),
                poster(factory.use_device(new_client(), applying), "/api/device/withdraw"),
            ]
        )

        status = db.scalar(select(NameRequest.status).where(NameRequest.id == request.id))
        bound = db.scalar(select(Device.id).where(Device.resident_id == resident.id))
        # 取り下げは常に 200。承認は、先に取り下げられていれば 409 になる
        assert statuses[1] == 200
        if status == "approved":
            assert statuses[0] == 200
            assert bound == applying.device.id
        else:
            assert status == "withdrawn"
            assert statuses[0] == 409
            assert bound == old.device.id


class TestHealthCheckSubmission:
    def test_same_submission_at_once_is_saved_once(
        self, factory: Factory, new_client: Callable[[], TestClient], db: Session
    ) -> None:
        # 通信の再送が先の送信の処理中に届いても、1件だけ保存する(005 FR-019、SC-005)
        group = factory.group(factory.admin())
        device = factory.device(group, factory.resident(group, "たろう"))
        clients = [factory.use_device(new_client(), device) for _ in range(4)]
        set_id = clients[0].get("/api/device/health-questions").json()["question_set_id"]
        payload = {
            "submission_id": str(uuid.uuid4()),
            "question_set_id": set_id,
            "answers": [2, 0, 0],
        }
        responses: list = [None] * len(clients)

        def sender(index: int) -> Callable[[], int]:
            def call() -> int:
                responses[index] = clients[index].post("/api/device/health-checks", json=payload)
                return responses[index].status_code

            return call

        statuses = run_together([sender(i) for i in range(len(clients))])

        assert sorted(statuses) == [200] * (len(clients) - 1) + [201]
        assert len({r.json()["id"] for r in responses}) == 1
        assert all(r.json()["has_negative"] is True for r in responses)
        assert count(db, HealthCheck) == 1
