"""入口からのコードの入力(US2、FR-009、FR-035、FR-040)。"""

import re
from collections.abc import Callable
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.errors import ApiError
from app.models import Admin, CareGroup, GroupEntry, Membership
from app.services.entries import disable_code, issue_code
from tests.conftest import Factory, FrozenClock, TestSession

WRONG = "zzzzzz"


def start(client: TestClient, token: str, name: str, code: str):
    return client.post(f"/api/entries/{token}/resident", json={"name": name, "code": code})


@pytest.fixture
def group(factory: Factory) -> CareGroup:
    # 試験の誤ったコードと偶然に一致しないよう、コードを固定する
    group = factory.group(factory.admin())
    factory.update_entry(group, "resident", code="abc123")
    return group


@pytest.fixture
def entry(factory: Factory, group: CareGroup) -> GroupEntry:
    return factory.entry(group, "resident")


class TestEntryInfo:
    def test_returns_only_the_kind(
        self, client: TestClient, factory: Factory, group: CareGroup, entry: GroupEntry
    ) -> None:
        # グループ名など、グループを特定できる情報を返さない(FR-040)
        response = client.get(f"/api/entries/{entry.entry_token}")
        assert response.status_code == 200
        assert response.json() == {"kind": "resident"}

        admin_entry = factory.entry(group, "admin")
        assert client.get(f"/api/entries/{admin_entry.entry_token}").json() == {"kind": "admin"}

    def test_unknown_entry_is_not_found(self, client: TestClient) -> None:
        response = client.get("/api/entries/unknown-token")
        assert response.status_code == 404
        assert response.json() == {"error": {"code": "not_found"}}

    def test_token_is_case_sensitive(self, client: TestClient, entry: GroupEntry) -> None:
        swapped = entry.entry_token.swapcase()
        assert swapped != entry.entry_token
        assert client.get(f"/api/entries/{swapped}").status_code == 404


class TestResidentEntry:
    def test_unknown_entry_is_not_found(self, client: TestClient) -> None:
        response = start(client, "unknown-token", "たろう", "abc123")
        assert response.status_code == 404
        assert response.json() == {"error": {"code": "not_found"}}

    def test_admin_entry_is_not_found(
        self, client: TestClient, factory: Factory, group: CareGroup
    ) -> None:
        # 管理者用の入口では、有効なコードがあっても利用者として始められない
        factory.update_entry(group, "admin", code="adm123")
        admin_entry = factory.entry(group, "admin")
        response = start(client, admin_entry.entry_token, "たろう", "adm123")
        assert response.status_code == 404
        assert response.json() == {"error": {"code": "not_found"}}
        assert factory.entry(group, "admin").failed_attempts == 0

    def test_response_does_not_contain_the_group_name(
        self, client: TestClient, entry: GroupEntry, group: CareGroup
    ) -> None:
        response = start(client, entry.entry_token, "たろう", "abc123")
        assert response.status_code == 201
        assert response.json() == {"state": "registered", "name": "たろう"}
        assert group.name not in response.text

    def test_uppercase_code_is_accepted(self, client: TestClient, entry: GroupEntry) -> None:
        assert start(client, entry.entry_token, "たろう", "ABC123").status_code == 201

    @pytest.mark.parametrize(
        "code", ["", "abc12", "abc1234", "abc 123", " abc123", "あいうえおか", "abc-12", WRONG]
    )
    def test_wrong_code_is_counted_whatever_its_format(
        self, client: TestClient, factory: Factory, group: CareGroup, entry: GroupEntry, code: str
    ) -> None:
        # 形式の誤りを 422 にすると数えられず、総当たりの手がかりにもなるので、同じ扱いにする
        response = start(client, entry.entry_token, "たろう", code)
        assert response.status_code == 400
        assert response.json() == {"error": {"code": "invalid_code"}}
        assert factory.entry(group).failed_attempts == 1

    def test_admin_code_is_a_wrong_code(
        self, client: TestClient, factory: Factory, group: CareGroup, entry: GroupEntry
    ) -> None:
        factory.update_entry(group, "admin", code="adm123")
        response = start(client, entry.entry_token, "たろう", "adm123")
        assert response.status_code == 400
        assert factory.entry(group).failed_attempts == 1

    def test_code_of_another_group_is_a_wrong_code(
        self, client: TestClient, factory: Factory, group: CareGroup, entry: GroupEntry
    ) -> None:
        other = factory.group(factory.admin(), name="よそのグループ")
        factory.update_entry(other, "resident", code="oth123")

        response = start(client, entry.entry_token, "たろう", "oth123")
        assert response.status_code == 400
        assert response.json() == {"error": {"code": "invalid_code"}}
        assert factory.entry(group).failed_attempts == 1
        assert factory.entry(other).failed_attempts == 0


class TestFailedAttempts:
    def test_count_is_stored_after_each_wrong_code(
        self, client: TestClient, factory: Factory, group: CareGroup, entry: GroupEntry
    ) -> None:
        # エラーの応答でロールバックされると、回数が残らず何度でも試せてしまう
        for expected in (1, 2, 3, 4):
            assert start(client, entry.entry_token, "たろう", WRONG).status_code == 400
            assert factory.entry(group).failed_attempts == expected

    def test_fifth_wrong_code_disables_the_code(
        self,
        new_client: Callable[[], TestClient],
        factory: Factory,
        group: CareGroup,
        entry: GroupEntry,
    ) -> None:
        # 端末を替えても、入口ごとに数える
        for _ in range(4):
            assert start(new_client(), entry.entry_token, "たろう", WRONG).status_code == 400

        response = start(new_client(), entry.entry_token, "たろう", WRONG)
        assert response.status_code == 409
        assert response.json() == {"error": {"code": "code_unavailable"}}

        stored = factory.entry(group)
        assert stored.code is None
        assert stored.disabled_reason == "too_many_failures"
        # 入口そのものは変わらない(FR-040)
        assert stored.entry_token == entry.entry_token

        # 無効になった後は、正しかったコードも受け付けない(SC-009)
        response = start(new_client(), entry.entry_token, "たろう", "abc123")
        assert response.status_code == 409
        assert response.json() == {"error": {"code": "code_unavailable"}}

    def test_success_resets_the_count(
        self,
        new_client: Callable[[], TestClient],
        factory: Factory,
        group: CareGroup,
        entry: GroupEntry,
    ) -> None:
        for _ in range(4):
            start(new_client(), entry.entry_token, "たろう", WRONG)
        assert start(new_client(), entry.entry_token, "たろう", "abc123").status_code == 201
        assert factory.entry(group).failed_attempts == 0

        # 連続ではないので、さらに4回誤っても無効にならない
        for _ in range(4):
            assert start(new_client(), entry.entry_token, "はなこ", WRONG).status_code == 400
        assert factory.entry(group).code == "abc123"

    def test_same_name_request_resets_the_count_and_is_not_a_mistake(
        self,
        new_client: Callable[[], TestClient],
        factory: Factory,
        group: CareGroup,
        entry: GroupEntry,
    ) -> None:
        assert start(new_client(), entry.entry_token, "たろう", "abc123").status_code == 201
        start(new_client(), entry.entry_token, "たろう", WRONG)
        assert factory.entry(group).failed_attempts == 1

        assert start(new_client(), entry.entry_token, "たろう", "abc123").status_code == 202
        assert factory.entry(group).failed_attempts == 0

    @pytest.mark.parametrize(
        "values",
        [
            {"code": None, "disabled_reason": "manual"},
            {"code": None, "disabled_reason": "too_many_failures", "failed_attempts": 5},
            {"code": None, "disabled_reason": None},
        ],
        ids=["disabled-manually", "disabled-by-failures", "not-issued"],
    )
    def test_input_is_not_counted_while_the_code_is_unavailable(
        self,
        client: TestClient,
        factory: Factory,
        group: CareGroup,
        entry: GroupEntry,
        values: dict,
    ) -> None:
        factory.update_entry(group, "resident", **values)
        before = factory.entry(group).failed_attempts

        for code in (WRONG, "abc123"):
            response = start(client, entry.entry_token, "たろう", code)
            assert response.status_code == 409
            assert response.json() == {"error": {"code": "code_unavailable"}}
        assert factory.entry(group).failed_attempts == before


# ---------- US4: コードの発行と無効化 ----------


def owner_of(group: CareGroup) -> Admin:
    """グループのオーナーを返す。`group` の fixture はオーナーを作るが、返さないため。"""
    with TestSession() as s:
        return s.scalar(
            select(Admin)
            .join(Membership, Membership.admin_id == Admin.id)
            .where(Membership.group_id == group.id, Membership.role == "owner")
        )


@pytest.fixture
def owner_client(factory: Factory, group: CareGroup, new_client) -> TestClient:
    return factory.login(new_client(), owner_of(group))


@pytest.fixture
def member_client(factory: Factory, group: CareGroup, new_client) -> TestClient:
    member = factory.admin()
    factory.membership(group, member, "member")
    return factory.login(new_client(), member)


def entries_path(group: CareGroup, suffix: str = "") -> str:
    return f"/api/groups/{group.id}/entries{suffix}"


class TestIssueResidentCode:
    def test_new_code_replaces_the_old_one(
        self,
        owner_client: TestClient,
        new_client: Callable[[], TestClient],
        factory: Factory,
        group: CareGroup,
        entry: GroupEntry,
    ) -> None:
        response = owner_client.post(entries_path(group, "/resident/issue"))
        assert response.status_code == 200
        body = response.json()
        assert re.fullmatch(r"[a-z0-9]{6}", body["code"])
        assert body["code"] != "abc123"
        assert body["status"] == "active"
        assert body["disabled_reason"] is None
        assert owner_client.get(entries_path(group)).json()["resident"] == body

        # 利用者用のコードには期限がない
        assert factory.entry(group).expires_at is None

        # それまでのコードは使えず、入力ミスに数える(FR-015)
        old = start(new_client(), entry.entry_token, "たろう", "abc123")
        assert old.status_code == 400
        assert old.json() == {"error": {"code": "invalid_code"}}
        assert factory.entry(group).failed_attempts == 1
        assert start(new_client(), entry.entry_token, "たろう", body["code"]).status_code == 201

    def test_issue_clears_failures_and_the_disabled_reason(
        self,
        member_client: TestClient,
        new_client: Callable[[], TestClient],
        factory: Factory,
        group: CareGroup,
        entry: GroupEntry,
    ) -> None:
        for _ in range(5):
            start(new_client(), entry.entry_token, "たろう", WRONG)
        assert factory.entry(group).disabled_reason == "too_many_failures"

        # メンバーも利用者用のコードを発行できる
        body = member_client.post(entries_path(group, "/resident/issue")).json()
        assert body["status"] == "active"
        assert body["disabled_reason"] is None
        stored = factory.entry(group)
        assert stored.failed_attempts == 0
        assert stored.disabled_reason is None
        assert start(new_client(), entry.entry_token, "たろう", body["code"]).status_code == 201

    def test_issue_resets_a_partial_count(
        self,
        owner_client: TestClient,
        new_client: Callable[[], TestClient],
        factory: Factory,
        group: CareGroup,
        entry: GroupEntry,
    ) -> None:
        # 回数は、現在のコードに対して数える。発行し直せば0から数え直す(FR-035)
        for _ in range(4):
            start(new_client(), entry.entry_token, "たろう", WRONG)
        owner_client.post(entries_path(group, "/resident/issue"))
        assert factory.entry(group).failed_attempts == 0
        for _ in range(4):
            assert start(new_client(), entry.entry_token, "たろう", WRONG).status_code == 400
        assert factory.entry(group).code is not None

    def test_entry_token_never_changes(
        self, owner_client: TestClient, factory: Factory, group: CareGroup
    ) -> None:
        # 配った QR やリンクを使い続けられるよう、発行や無効化で入口を変えない(FR-040)
        before = {kind: factory.entry(group, kind).entry_token for kind in ("resident", "admin")}
        urls = owner_client.get(entries_path(group)).json()
        for kind in ("resident", "admin"):
            for action in ("issue", "disable", "issue"):
                body = owner_client.post(entries_path(group, f"/{kind}/{action}")).json()
                assert body["url"] == urls[kind]["url"]
            assert factory.entry(group, kind).entry_token == before[kind]

    def test_existing_members_residents_and_devices_are_not_affected(
        self,
        owner_client: TestClient,
        member_client: TestClient,
        client: TestClient,
        group: CareGroup,
        entry: GroupEntry,
    ) -> None:
        assert start(client, entry.entry_token, "たろう", "abc123").status_code == 201

        for action in ("issue", "disable"):
            for kind in ("resident", "admin"):
                path = entries_path(group, f"/{kind}/{action}")
                assert owner_client.post(path).status_code == 200

        # 登録済みの端末、利用者、所属はそのまま(FR-015、FR-016)
        assert client.get("/api/device").json() == {"state": "registered", "name": "たろう"}
        residents = owner_client.get(f"/api/groups/{group.id}/residents").json()
        assert [r["name"] for r in residents] == ["たろう"]
        assert member_client.get(f"/api/groups/{group.id}").json()["role"] == "member"


class TestDisableCode:
    def test_disabled_code_is_not_accepted_and_not_counted(
        self,
        owner_client: TestClient,
        client: TestClient,
        factory: Factory,
        group: CareGroup,
        entry: GroupEntry,
    ) -> None:
        response = owner_client.post(entries_path(group, "/resident/disable"))
        assert response.status_code == 200
        body = response.json()
        assert body["code"] is None
        assert body["status"] == "disabled"
        assert body["disabled_reason"] == "manual"

        for code in ("abc123", WRONG):
            response = start(client, entry.entry_token, "たろう", code)
            assert response.status_code == 409
            assert response.json() == {"error": {"code": "code_unavailable"}}
        assert factory.entry(group).failed_attempts == 0

    def test_disable_keeps_the_reason_of_an_already_disabled_entry(
        self, owner_client: TestClient, factory: Factory, group: CareGroup
    ) -> None:
        factory.update_entry(
            group, "resident", code=None, disabled_reason="too_many_failures", failed_attempts=5
        )
        body = owner_client.post(entries_path(group, "/resident/disable")).json()
        assert body["disabled_reason"] == "too_many_failures"

    def test_disable_does_nothing_to_a_not_issued_entry(
        self, owner_client: TestClient, group: CareGroup
    ) -> None:
        body = owner_client.post(entries_path(group, "/admin/disable")).json()
        assert body["status"] == "not_issued"
        assert body["disabled_reason"] is None

    def test_disable_twice(self, owner_client: TestClient, group: CareGroup) -> None:
        first = owner_client.post(entries_path(group, "/resident/disable")).json()
        second = owner_client.post(entries_path(group, "/resident/disable"))
        assert second.status_code == 200
        assert second.json() == first


class TestAdminCode:
    def test_code_is_valid_for_thirty_minutes(
        self,
        owner_client: TestClient,
        factory: Factory,
        group: CareGroup,
        frozen_clock: FrozenClock,
    ) -> None:
        response = owner_client.post(entries_path(group, "/admin/issue"))
        assert response.status_code == 200
        body = response.json()
        assert re.fullmatch(r"[a-z0-9]{6}", body["code"])
        assert body["status"] == "active"
        expires_at = frozen_clock.now + timedelta(minutes=30)
        assert body["expires_at"] == expires_at.isoformat() + "Z"
        assert factory.entry(group, "admin").expires_at == expires_at

        frozen_clock.advance(minutes=29, seconds=59)
        assert owner_client.get(entries_path(group)).json()["admin"]["status"] == "active"

        frozen_clock.advance(seconds=1)
        view = owner_client.get(entries_path(group)).json()["admin"]
        # 期限切れのコードは使えないので、発行する前と同じ表示に戻す(FR-048)
        assert view["status"] == "not_issued"
        assert view["code"] is None
        assert view["expires_at"] is None
        assert body["code"] not in str(view)

    def test_expired_code_is_not_accepted_and_not_counted(
        self,
        owner_client: TestClient,
        new_client: Callable[[], TestClient],
        factory: Factory,
        group: CareGroup,
        frozen_clock: FrozenClock,
    ) -> None:
        code = owner_client.post(entries_path(group, "/admin/issue")).json()["code"]
        token = factory.entry(group, "admin").entry_token
        applicant = factory.login(new_client(), factory.admin())
        frozen_clock.advance(minutes=30)

        for value in (code, WRONG):
            response = applicant.post(f"/api/entries/{token}/join", json={"code": value})
            assert response.status_code == 409
            assert response.json() == {"error": {"code": "code_unavailable"}}
        assert factory.entry(group, "admin").failed_attempts == 0

    def test_reissue_after_expiry_starts_a_new_period(
        self,
        owner_client: TestClient,
        new_client: Callable[[], TestClient],
        factory: Factory,
        group: CareGroup,
        frozen_clock: FrozenClock,
    ) -> None:
        old = owner_client.post(entries_path(group, "/admin/issue")).json()["code"]
        frozen_clock.advance(hours=1)

        body = owner_client.post(entries_path(group, "/admin/issue")).json()
        assert body["status"] == "active"
        assert body["code"] != old
        assert factory.entry(group, "admin").expires_at == frozen_clock.now + timedelta(minutes=30)

        token = factory.entry(group, "admin").entry_token
        applicant = factory.login(new_client(), factory.admin())
        join = applicant.post(f"/api/entries/{token}/join", json={"code": body["code"]})
        assert join.status_code == 202

    def test_only_one_admin_code_is_valid_at_a_time(
        self,
        owner_client: TestClient,
        new_client: Callable[[], TestClient],
        factory: Factory,
        group: CareGroup,
    ) -> None:
        first = owner_client.post(entries_path(group, "/admin/issue")).json()["code"]
        second = owner_client.post(entries_path(group, "/admin/issue")).json()["code"]
        token = factory.entry(group, "admin").entry_token
        applicant = factory.login(new_client(), factory.admin())

        path = f"/api/entries/{token}/join"
        assert applicant.post(path, json={"code": first}).status_code == 400
        assert applicant.post(path, json={"code": second}).status_code == 202

    def test_member_cannot_issue_or_disable_the_admin_code(
        self, member_client: TestClient, factory: Factory, group: CareGroup
    ) -> None:
        for action in ("issue", "disable"):
            response = member_client.post(entries_path(group, f"/admin/{action}"))
            assert response.status_code == 403
            assert response.json() == {"error": {"code": "owner_required"}}
        assert factory.entry(group, "admin").code is None

    @pytest.mark.parametrize("action", [issue_code, disable_code])
    def test_admin_who_lost_ownership_cannot_change_the_admin_code(
        self, factory: Factory, group: CareGroup, action: Callable
    ) -> None:
        # 権限の確認(依存)を通った直後にオーナーでなくなった場合を、サービスを直接呼んで再現する
        factory.issue_admin_code(group, "adm123")
        demoted = factory.admin()
        factory.membership(group, demoted, role="member")
        with TestSession() as session:
            with pytest.raises(ApiError) as raised:
                action(session, group.id, "admin", actor_id=demoted.id)
        assert (raised.value.status, raised.value.code) == (403, "owner_required")
        assert factory.entry(group, "admin").code == "adm123"

    def test_codes_are_unique_across_entries(
        self, owner_client: TestClient, factory: Factory, group: CareGroup
    ) -> None:
        codes = set()
        for _ in range(20):
            codes.add(owner_client.post(entries_path(group, "/admin/issue")).json()["code"])
            codes.add(owner_client.post(entries_path(group, "/resident/issue")).json()["code"])
        assert len(codes) == 40
        assert all(re.fullmatch(r"[a-z0-9]{6}", code) for code in codes)


class TestPrefilledUrl:
    """展示用のコード入りの入口(FR-042、R17)。"""

    def test_owner_and_member_both_get_the_prefilled_url(
        self, owner_client: TestClient, member_client: TestClient, group: CareGroup
    ) -> None:
        for client in (owner_client, member_client):
            resident = client.get(entries_path(group)).json()["resident"]
            assert resident["status"] == "active"
            assert resident["prefilled_url"] == f"{resident['url']}?code=abc123"

    def test_admin_entry_has_no_prefilled_url(
        self, owner_client: TestClient, group: CareGroup
    ) -> None:
        # 管理者用のコードを URL に載せると、リンクを見ただけの人が参加を申請できてしまう
        issued = owner_client.post(entries_path(group, "/admin/issue")).json()
        assert "prefilled_url" not in issued
        assert "prefilled_url" not in owner_client.get(entries_path(group)).json()["admin"]

    @pytest.mark.parametrize(
        "values",
        [
            {"code": None, "disabled_reason": "manual"},
            {"code": None, "disabled_reason": "too_many_failures"},
            {"code": None, "disabled_reason": None},
        ],
        ids=["disabled-manually", "disabled-by-failures", "not-issued"],
    )
    def test_prefilled_url_is_null_unless_active(
        self, owner_client: TestClient, factory: Factory, group: CareGroup, values: dict
    ) -> None:
        factory.update_entry(group, "resident", **values)
        resident = owner_client.get(entries_path(group)).json()["resident"]
        assert resident["prefilled_url"] is None
        assert resident["url"]

    def test_prefilled_url_follows_the_current_code(
        self, owner_client: TestClient, group: CareGroup
    ) -> None:
        owner_client.post(entries_path(group, "/resident/disable"))
        assert owner_client.get(entries_path(group)).json()["resident"]["prefilled_url"] is None

        issued = owner_client.post(entries_path(group, "/resident/issue")).json()
        assert issued["prefilled_url"] == f"{issued['url']}?code={issued['code']}"

    def test_old_prefilled_code_is_a_wrong_code_after_reissue(
        self,
        owner_client: TestClient,
        new_client: Callable[[], TestClient],
        factory: Factory,
        group: CareGroup,
        entry: GroupEntry,
    ) -> None:
        # 印刷した古い QR を使うと、手で入力した場合と同じく入力ミスに数える(R17)
        old_url = owner_client.get(entries_path(group)).json()["resident"]["prefilled_url"]
        old_code = old_url.split("?code=")[1]
        owner_client.post(entries_path(group, "/resident/issue"))

        response = start(new_client(), entry.entry_token, "たろう", old_code)
        assert response.status_code == 400
        assert response.json() == {"error": {"code": "invalid_code"}}
        assert factory.entry(group).failed_attempts == 1
