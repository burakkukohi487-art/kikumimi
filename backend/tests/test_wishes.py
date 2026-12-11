"""要望(005 US2、US3。FR-007〜012、FR-019、FR-026、FR-027)。"""

import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import timedelta

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Admin, CareGroup, Resident, Wish
from tests.conftest import Factory, FrozenClock


@dataclass
class Scene:
    """1つのグループに、オーナーと、登録済みの端末を持つ利用者が1人いる。"""

    owner: Admin
    group: CareGroup
    resident: Resident
    device: TestClient
    admin: TestClient

    @property
    def list_path(self) -> str:
        return f"/api/groups/{self.group.id}/wishes"

    def send(self, **body: object) -> httpx.Response:
        payload = {"submission_id": str(uuid.uuid4()), "category": "drink", **body}
        return self.device.post("/api/device/wishes", json=payload)


@pytest.fixture
def scene(factory: Factory, new_client: Callable[[], TestClient]) -> Scene:
    owner = factory.admin()
    group = factory.group(owner)
    resident = factory.resident(group, "たろう")
    device = factory.use_device(new_client(), factory.device(group, resident))
    return Scene(owner, group, resident, device, factory.login(new_client(), owner))


def count_wishes(db: Session) -> int:
    return db.scalar(select(func.count()).select_from(Wish))


class TestSend:
    def test_saved_as_open(self, scene: Scene, db: Session) -> None:
        response = scene.send(category="talk", note="お茶がいいです")

        assert response.status_code == 201
        wish = db.get(Wish, response.json()["id"])
        assert response.json() == {"id": wish.id}
        assert wish.status == "open"
        assert wish.category == "talk"
        assert wish.note == "お茶がいいです"
        assert wish.group_id == scene.group.id
        assert wish.resident_id == scene.resident.id
        assert wish.done_by is None
        assert wish.done_at is None

    @pytest.mark.parametrize("category", ["talk", "drink", "room_temp", "health", "other"])
    def test_every_category_can_be_sent_without_a_note(
        self, scene: Scene, db: Session, category: str
    ) -> None:
        # 「そのほか」も文なしで送れる。文を書けない利用者でも職員を呼べるようにするため
        response = scene.send(category=category)

        assert response.status_code == 201
        assert db.get(Wish, response.json()["id"]).note is None

    @pytest.mark.parametrize("category", ["water", "", "TALK", None])
    def test_unknown_category_is_rejected(
        self, scene: Scene, db: Session, category: object
    ) -> None:
        response = scene.send(category=category)

        assert response.status_code == 422
        assert response.json() == {"error": {"code": "validation_error"}}
        assert count_wishes(db) == 0

    @pytest.mark.parametrize("note", [None, "", "   ", "　 　"])
    def test_empty_note_is_saved_as_null(self, scene: Scene, db: Session, note: object) -> None:
        response = scene.send(note=note)

        assert response.status_code == 201
        assert db.get(Wish, response.json()["id"]).note is None

    def test_note_is_normalized(self, scene: Scene, db: Session) -> None:
        # 前後の空白(全角を含む)を除き、濁点が分かれた形を合成済みの形にそろえる
        response = scene.send(note="　 ほうじ ")

        assert response.status_code == 201
        assert db.get(Wish, response.json()["id"]).note == "ほうじ"

    def test_note_up_to_100_characters(self, scene: Scene, db: Session) -> None:
        # 絵文字も1文字と数える。画面(lib/text.ts)と同じ数え方にするため
        note = "😀" * 100
        response = scene.send(note=note)

        assert response.status_code == 201
        assert db.get(Wish, response.json()["id"]).note == note

    def test_note_over_100_characters_is_rejected(self, scene: Scene, db: Session) -> None:
        response = scene.send(note="あ" * 101)

        assert response.status_code == 422
        assert response.json() == {"error": {"code": "validation_error"}}
        assert count_wishes(db) == 0

    def test_spaces_do_not_count_toward_the_limit(self, scene: Scene) -> None:
        assert scene.send(note=f"  {'あ' * 100}　").status_code == 201

    @pytest.mark.parametrize("submission_id", ["", "abc", None])
    def test_submission_id_must_be_a_uuid(
        self, scene: Scene, db: Session, submission_id: object
    ) -> None:
        assert scene.send(submission_id=submission_id).status_code == 422
        assert count_wishes(db) == 0

    def test_same_wish_twice_is_saved_twice(self, scene: Scene, db: Session) -> None:
        # 同じ項目を続けて送っても、別の要望としてそれぞれ保存する(spec の Edge Cases)
        first = scene.send(category="drink")
        second = scene.send(category="drink")

        assert first.status_code == second.status_code == 201
        assert first.json()["id"] != second.json()["id"]
        assert count_wishes(db) == 2

    def test_resend_returns_the_first_wish(self, scene: Scene, db: Session) -> None:
        # 通信の再送やボタンの連打は1回分にする(FR-019)。本文が違っても最初の内容を返す
        submission_id = str(uuid.uuid4())
        first = scene.send(submission_id=submission_id, category="drink", note="お茶")
        again = scene.send(submission_id=submission_id, category="talk", note="ちがう")

        assert first.status_code == 201
        assert again.status_code == 200
        assert again.json() == first.json()
        assert count_wishes(db) == 1
        wish = db.get(Wish, first.json()["id"])
        assert (wish.category, wish.note) == ("drink", "お茶")

    def test_same_submission_id_from_another_resident_is_separate(
        self, scene: Scene, factory: Factory, new_client: Callable[[], TestClient], db: Session
    ) -> None:
        # 一意なのは利用者ごと。別の利用者の送信を、自分の再送として扱わない
        other = factory.resident(scene.group, "はなこ")
        other_device = factory.use_device(new_client(), factory.device(scene.group, other))
        submission_id = str(uuid.uuid4())
        mine = scene.send(submission_id=submission_id)
        theirs = other_device.post(
            "/api/device/wishes", json={"submission_id": submission_id, "category": "drink"}
        )

        assert mine.status_code == theirs.status_code == 201
        assert mine.json()["id"] != theirs.json()["id"]
        assert count_wishes(db) == 2

    def test_extra_fields_are_rejected(self, scene: Scene, db: Session) -> None:
        # 状態や対応者を端末から決めさせない
        assert scene.send(status="done").status_code == 422
        assert count_wishes(db) == 0


class TestDeviceHome:
    def test_recent_wishes_newest_first(
        self, scene: Scene, factory: Factory, frozen_clock: FrozenClock
    ) -> None:
        now = frozen_clock.now
        older = factory.wish(scene.resident, category="talk", created_at=now - timedelta(hours=3))
        newer = factory.wish(
            scene.resident,
            category="drink",
            note="お茶",
            created_at=now - timedelta(hours=1),
        )

        response = scene.device.get("/api/device/home")

        assert response.status_code == 200
        wishes = response.json()["wishes"]
        assert [w["id"] for w in wishes] == [newer.id, older.id]
        assert wishes[0] == {
            "id": newer.id,
            "category": "drink",
            "note": "お茶",
            "status": "open",
            "created_at": (now - timedelta(hours=1)).isoformat() + "Z",
        }

    def test_only_within_24_hours(
        self, scene: Scene, factory: Factory, frozen_clock: FrozenClock
    ) -> None:
        now = frozen_clock.now
        inside = factory.wish(scene.resident, created_at=now - timedelta(hours=24, seconds=-1))
        factory.wish(scene.resident, created_at=now - timedelta(hours=24, seconds=1))

        wishes = scene.device.get("/api/device/home").json()["wishes"]

        assert [w["id"] for w in wishes] == [inside.id]

    def test_disappears_after_24_hours(self, scene: Scene, frozen_clock: FrozenClock) -> None:
        assert scene.send().status_code == 201
        assert len(scene.device.get("/api/device/home").json()["wishes"]) == 1

        frozen_clock.advance(hours=24, seconds=1)

        assert scene.device.get("/api/device/home").json()["wishes"] == []

    def test_only_my_wishes(self, scene: Scene, factory: Factory) -> None:
        # 同じグループの他の利用者の要望は見せない
        other = factory.resident(scene.group, "はなこ")
        factory.wish(other)
        mine = factory.wish(scene.resident)

        wishes = scene.device.get("/api/device/home").json()["wishes"]

        assert [w["id"] for w in wishes] == [mine.id]

    def test_done_wish_does_not_reveal_the_admin(self, scene: Scene, factory: Factory) -> None:
        # 利用者の画面には状態だけを出し、対応した管理者は返さない(contracts/api.md)
        factory.wish(scene.resident, status="done", done_by=scene.owner)

        wishes = scene.device.get("/api/device/home").json()["wishes"]

        assert wishes[0]["status"] == "done"
        assert set(wishes[0]) == {"id", "category", "note", "status", "created_at"}
        assert scene.owner.name not in str(wishes)

    def test_sent_wish_shows_as_open(self, scene: Scene) -> None:
        sent = scene.send(category="room_temp", note="さむいです").json()

        wishes = scene.device.get("/api/device/home").json()["wishes"]

        assert [(w["id"], w["status"], w["note"]) for w in wishes] == [
            (sent["id"], "open", "さむいです")
        ]


class TestAdminList:
    def test_open_wishes_oldest_first(
        self, scene: Scene, factory: Factory, frozen_clock: FrozenClock
    ) -> None:
        now = frozen_clock.now
        other = factory.resident(scene.group, "はなこ")
        newer = factory.wish(other, category="talk", created_at=now - timedelta(minutes=5))
        older = factory.wish(
            scene.resident, category="drink", note="お茶", created_at=now - timedelta(hours=2)
        )
        # 対応済みは未対応の一覧に出さない
        factory.wish(scene.resident, status="done", done_by=scene.owner)

        response = scene.admin.get(scene.list_path, params={"status": "open"})

        assert response.status_code == 200
        body = response.json()
        assert body["has_more"] is False
        assert [w["id"] for w in body["items"]] == [older.id, newer.id]
        assert body["items"][0] == {
            "id": older.id,
            "resident": {"id": scene.resident.id, "name": "たろう"},
            "category": "drink",
            "note": "お茶",
            "status": "open",
            "created_at": (now - timedelta(hours=2)).isoformat() + "Z",
            "done_by": None,
            "done_at": None,
        }
        assert body["items"][1]["resident"] == {"id": other.id, "name": "はなこ"}

    def test_sent_wish_appears_in_the_list(self, scene: Scene) -> None:
        sent = scene.send(category="health", note="ひざが痛い").json()

        items = scene.admin.get(scene.list_path, params={"status": "open"}).json()["items"]

        assert [(w["id"], w["category"], w["note"]) for w in items] == [
            (sent["id"], "health", "ひざが痛い")
        ]

    def test_same_time_is_ordered_by_id(
        self, scene: Scene, factory: Factory, frozen_clock: FrozenClock
    ) -> None:
        # 同じ秒に届いた要望の順が、読み込みのたびに入れ替わらないようにする(research R8)
        wishes = [factory.wish(scene.resident, created_at=frozen_clock.now) for _ in range(5)]

        items = scene.admin.get(scene.list_path, params={"status": "open"}).json()["items"]

        assert [w["id"] for w in items] == sorted(w.id for w in wishes)

    def test_member_sees_the_same_list(
        self, scene: Scene, factory: Factory, new_client: Callable[[], TestClient]
    ) -> None:
        member = factory.admin()
        factory.membership(scene.group, member, "member")
        factory.wish(scene.resident)

        response = factory.login(new_client(), member).get(
            scene.list_path, params={"status": "open"}
        )

        assert response.status_code == 200
        assert len(response.json()["items"]) == 1

    def test_other_groups_are_not_included(self, scene: Scene, factory: Factory) -> None:
        other_group = factory.group(factory.admin(), name="よそのグループ")
        factory.wish(factory.resident(other_group, "よその人"))
        mine = factory.wish(scene.resident)

        items = scene.admin.get(scene.list_path, params={"status": "open"}).json()["items"]

        assert [w["id"] for w in items] == [mine.id]
        assert "よその人" not in str(items)

    def test_paging(self, scene: Scene, factory: Factory, frozen_clock: FrozenClock) -> None:
        start = frozen_clock.now - timedelta(hours=1)
        wishes = [
            factory.wish(scene.resident, created_at=start + timedelta(seconds=i)) for i in range(51)
        ]

        first = scene.admin.get(scene.list_path, params={"status": "open"}).json()
        second = scene.admin.get(scene.list_path, params={"status": "open", "offset": 50}).json()

        # 既定は50件ずつ。51件目があるので、続きがあることを知らせる
        assert [w["id"] for w in first["items"]] == [w.id for w in wishes[:50]]
        assert first["has_more"] is True
        assert [w["id"] for w in second["items"]] == [wishes[50].id]
        assert second["has_more"] is False

    def test_limit(self, scene: Scene, factory: Factory) -> None:
        for _ in range(3):
            factory.wish(scene.resident)

        body = scene.admin.get(scene.list_path, params={"status": "open", "limit": 2}).json()

        assert len(body["items"]) == 2
        assert body["has_more"] is True

    @pytest.mark.parametrize(
        "params",
        [
            {},
            {"status": "all"},
            {"status": "open", "offset": -1},
            {"status": "open", "limit": 0},
            {"status": "open", "limit": 101},
        ],
    )
    def test_invalid_query(self, scene: Scene, params: dict) -> None:
        response = scene.admin.get(scene.list_path, params=params)

        assert response.status_code == 422
        assert response.json() == {"error": {"code": "validation_error"}}


class TestDone:
    """要望を対応済みにする・未対応に戻す(005 US3。FR-009〜011)。"""

    def action(self, scene: Scene, wish_id: str, name: str) -> httpx.Response:
        return scene.admin.post(f"{scene.list_path}/{wish_id}/{name}")

    def notifications(self, scene: Scene) -> int:
        return scene.admin.get(f"/api/groups/{scene.group.id}/notifications").json()["open_wishes"]

    def test_mark_done(
        self, scene: Scene, factory: Factory, frozen_clock: FrozenClock, db: Session
    ) -> None:
        wish = factory.wish(scene.resident, note="お茶")
        assert self.notifications(scene) == 1

        response = self.action(scene, wish.id, "done")

        assert response.status_code == 200
        body = response.json()
        assert body["id"] == wish.id
        assert body["status"] == "done"
        assert body["done_by"] == {"id": scene.owner.id, "name": scene.owner.name}
        assert body["done_at"] == frozen_clock.now.isoformat() + "Z"
        assert body["resident"] == {"id": scene.resident.id, "name": "たろう"}
        saved = db.get(Wish, wish.id)
        assert (saved.status, saved.done_by, saved.done_at) == (
            "done",
            scene.owner.id,
            frozen_clock.now,
        )
        # 対応済みにすると、未対応の一覧と通知から消える(FR-010)
        assert self.notifications(scene) == 0
        open_items = scene.admin.get(scene.list_path, params={"status": "open"}).json()["items"]
        assert open_items == []

    def test_member_can_mark_done(
        self, scene: Scene, factory: Factory, new_client: Callable[[], TestClient]
    ) -> None:
        member = factory.admin()
        factory.membership(scene.group, member, "member")
        wish = factory.wish(scene.resident)

        response = factory.login(new_client(), member).post(f"{scene.list_path}/{wish.id}/done")

        assert response.status_code == 200
        assert response.json()["done_by"]["id"] == member.id

    def test_already_done(self, scene: Scene, factory: Factory, db: Session) -> None:
        other = factory.admin()
        wish = factory.wish(scene.resident, status="done", done_by=other)

        response = self.action(scene, wish.id, "done")

        # 先に対応した管理者の記録を上書きしない(FR-011)
        assert response.status_code == 409
        assert response.json() == {"error": {"code": "already_done"}}
        assert db.get(Wish, wish.id).done_by == other.id

    def test_reopen(self, scene: Scene, factory: Factory, db: Session) -> None:
        wish = factory.wish(scene.resident, status="done", done_by=scene.owner)
        assert self.notifications(scene) == 0

        response = self.action(scene, wish.id, "reopen")

        assert response.status_code == 200
        body = response.json()
        assert (body["status"], body["done_by"], body["done_at"]) == ("open", None, None)
        saved = db.get(Wish, wish.id)
        assert (saved.status, saved.done_by, saved.done_at) == ("open", None, None)
        assert self.notifications(scene) == 1

    def test_already_open(self, scene: Scene, factory: Factory) -> None:
        wish = factory.wish(scene.resident)

        response = self.action(scene, wish.id, "reopen")

        assert response.status_code == 409
        assert response.json() == {"error": {"code": "already_open"}}

    @pytest.mark.parametrize("name", ["done", "reopen"])
    def test_other_group_looks_like_a_missing_wish(
        self, scene: Scene, factory: Factory, db: Session, name: str
    ) -> None:
        # 他のグループの要望の ID は、存在しない ID と同じ 404 にする(FR-024)
        other_group = factory.group(factory.admin(), name="よそのグループ")
        status = "open" if name == "done" else "done"
        other = factory.wish(
            factory.resident(other_group, "よその人"),
            status=status,
            done_by=factory.admin() if status == "done" else None,
        )
        missing = str(uuid.uuid4())

        for wish_id in (other.id, missing):
            response = self.action(scene, wish_id, name)
            assert response.status_code == 404
            assert response.json() == {"error": {"code": "not_found"}}
        assert db.get(Wish, other.id).status == status

    def test_done_list_newest_first_with_the_admin(
        self,
        scene: Scene,
        factory: Factory,
        frozen_clock: FrozenClock,
        new_client: Callable[[], TestClient],
    ) -> None:
        member = factory.admin(name="さとう")
        factory.membership(scene.group, member, "member")
        member_client = factory.login(new_client(), member)
        first = factory.wish(scene.resident, created_at=frozen_clock.now - timedelta(hours=1))
        second = factory.wish(scene.resident, created_at=frozen_clock.now - timedelta(hours=2))

        assert self.action(scene, first.id, "done").status_code == 200
        frozen_clock.advance(minutes=5)
        assert member_client.post(f"{scene.list_path}/{second.id}/done").status_code == 200

        items = scene.admin.get(scene.list_path, params={"status": "done"}).json()["items"]

        # 対応した日時の新しい順。送った日時の順ではない(FR-012)
        assert [w["id"] for w in items] == [second.id, first.id]
        assert items[0]["done_by"] == {"id": member.id, "name": "さとう"}
        assert items[1]["done_by"] == {"id": scene.owner.id, "name": scene.owner.name}

    def test_resident_home_shows_the_status(self, scene: Scene) -> None:
        wish_id = scene.send().json()["id"]

        def status() -> str:
            return scene.device.get("/api/device/home").json()["wishes"][0]["status"]

        assert status() == "open"
        assert self.action(scene, wish_id, "done").status_code == 200
        assert status() == "done"
        assert self.action(scene, wish_id, "reopen").status_code == 200
        assert status() == "open"
