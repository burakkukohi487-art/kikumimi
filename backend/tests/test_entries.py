"""入口からのコードの入力(US2、FR-009、FR-035、FR-040)。"""

from collections.abc import Callable

import pytest
from fastapi.testclient import TestClient

from app.models import CareGroup, GroupEntry
from tests.conftest import Factory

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
