"""全 API の権限の網羅試験(FR-031〜033、FR-041、SC-004、SC-005、SC-011)。

API ごとに「未ログイン、非所属、申請中、メンバー、オーナー、端末のみ」の6つの立場で呼び、
期待するステータスと一致するか確かめる。`app.routes` の API のうち表にないものがあると
失敗するので、ルーターを追加したストーリーでは必ず表の行も追加する。
"""

from collections.abc import Callable
from dataclasses import dataclass, field

import pytest
from fastapi.routing import APIRoute, iter_route_contexts
from fastapi.testclient import TestClient

from app.main import app
from tests.conftest import Factory

ROLES = ("anon", "outsider", "applicant", "member", "owner", "device")

# 期待値に文字列を書いたときは、そのエラーコードとステータスを確かめる
ERROR_STATUS = {
    "not_authenticated": 401,
    "device_not_found": 401,
    "not_found": 404,
    "owner_required": 403,
    "device_busy": 409,
    "device_in_use": 409,
    "admin_logged_in": 409,
    "last_owner": 409,
    "no_conversation": 409,
}


@dataclass
class Case:
    """表の1行。

    Attributes:
        method: HTTP メソッド。
        path: ルーターに登録したパスのテンプレート。
        expect: 立場ごとの期待値。数値なら成功のステータス、文字列ならエラーコード。
        body: 送る JSON の本文。`World.values` から本文を作る関数でもよい。
        params: パスの変数に入れる値の名前。`World.values` のキー。
    """

    method: str
    path: str
    expect: dict[str, int | str]
    body: dict | Callable[[dict[str, str]], dict] | None = None
    params: dict[str, str] = field(default_factory=dict)

    @property
    def id(self) -> str:
        return f"{self.method} {self.path}"


def same_for_all(value: int | str) -> dict[str, int | str]:
    return dict.fromkeys(ROLES, value)


LOGGED_IN = {"outsider", "applicant", "member", "owner"}


def logged_in(ok: int) -> dict[str, int | str]:
    """ログインしていれば誰でも使える API。"""
    return {
        role: ok if role in LOGGED_IN else "not_authenticated" for role in ROLES
    }


def members(ok: int) -> dict[str, int | str]:
    """所属していれば使える API。非所属と申請中には存在を隠す(FR-031、SC-011)。"""
    return {
        "anon": "not_authenticated",
        "outsider": "not_found",
        "applicant": "not_found",
        "member": ok,
        "owner": ok,
        "device": "not_authenticated",
    }


def device_only(ok: int | str) -> dict[str, int | str]:
    """端末の Cookie があれば使える API。管理者のログインでは使えない。"""
    return {role: ok if role == "device" else "device_not_found" for role in ROLES}


def owners(ok: int) -> dict[str, int | str]:
    """オーナーだけが使える API(FR-041)。"""
    return {**members(ok), "member": "owner_required"}


GROUP = {"group_id": "group_id"}
RESIDENT_ENTRY = {"token": "resident_token"}

# 各ストーリーで行を追加する
CASES: list[Case] = [
    # --- US1: 管理者アカウント ---
    # 利用者として利用中の端末では、管理者として登録もログインもできない(FR-044)
    Case(
        "POST",
        "/api/auth/register",
        {**same_for_all(201), "device": "device_in_use"},
        body={"name": "あたらしい", "email": "new-admin@example.com", "password": "password123"},
    ),
    Case(
        "POST",
        "/api/auth/login",
        {**same_for_all(200), "device": "device_in_use"},
        # World の最初の管理者(オーナー)の認証情報
        body={"email": "admin1@example.com", "password": "password123"},
    ),
    Case("POST", "/api/auth/logout", logged_in(204)),
    Case("GET", "/api/auth/me", logged_in(200)),
    # --- US1: グループ ---
    Case("GET", "/api/groups", logged_in(200)),
    Case("POST", "/api/groups", logged_in(201), body={"name": "新しいグループ"}),
    Case("GET", "/api/groups/{group_id}", members(200), params=GROUP),
    Case("GET", "/api/groups/{group_id}/entries", members(200), params=GROUP),
    # --- US2: 入口からの入力と端末 ---
    # 入口は URL を知っていれば誰でも開ける。利用者はログインしないためである
    Case("GET", "/api/entries/{token}", same_for_all(200), params=RESIDENT_ENTRY),
    Case(
        "POST",
        "/api/entries/{token}/resident",
        # 管理者としてログイン中のブラウザでは、利用者として始められない(FR-044)。
        # 登録済みの端末は、切り替えるまで別の利用者になれない
        {
            **dict.fromkeys(LOGGED_IN, "admin_logged_in"),
            "anon": 201,
            "device": "device_busy",
        },
        body=lambda values: {"name": "はなこ", "code": values["resident_code"]},
        params=RESIDENT_ENTRY,
    ),
    Case("GET", "/api/device", same_for_all(200)),
    Case("POST", "/api/device/touch", device_only(204)),
    Case("POST", "/api/device/switch", device_only(200)),
    # --- US3: 利用者一覧 ---
    Case("GET", "/api/groups/{group_id}/residents", members(200), params=GROUP),
    # 利用者の登録解除は、メンバーも行える(FR-041、FR-047)
    Case(
        "DELETE",
        "/api/groups/{group_id}/residents/{resident_id}",
        members(204),
        params={**GROUP, "resident_id": "resident_id"},
    ),
    # --- US4: コードの発行と無効化 ---
    # 利用者用は所属していれば扱える。管理者用はオーナーに限る(FR-041)
    Case("POST", "/api/groups/{group_id}/entries/resident/issue", members(200), params=GROUP),
    Case("POST", "/api/groups/{group_id}/entries/resident/disable", members(200), params=GROUP),
    Case("POST", "/api/groups/{group_id}/entries/admin/issue", owners(200), params=GROUP),
    Case("POST", "/api/groups/{group_id}/entries/admin/disable", owners(200), params=GROUP),
    # --- US4: 参加申請 ---
    Case(
        "POST",
        "/api/entries/{token}/join",
        {
            "anon": "not_authenticated",
            "outsider": 202,
            # すでに未処理の申請があるので、同じ申請のまま受け付ける
            "applicant": 202,
            "member": 200,
            "owner": 200,
            "device": "not_authenticated",
        },
        body=lambda values: {"code": values["admin_code"]},
        params={"token": "admin_token"},
    ),
    # 入口を開いた時点の自分の状態。グループ名は、所属か申請中の管理者にだけ返す(FR-045)
    Case("GET", "/api/entries/{token}/join", logged_in(200), params={"token": "admin_token"}),
    Case("GET", "/api/me/join-requests", logged_in(200)),
    Case("GET", "/api/groups/{group_id}/join-requests", owners(200), params=GROUP),
    Case(
        "POST",
        "/api/groups/{group_id}/join-requests/{request_id}/approve",
        owners(200),
        params={**GROUP, "request_id": "join_request_id"},
    ),
    Case(
        "POST",
        "/api/groups/{group_id}/join-requests/{request_id}/reject",
        owners(200),
        params={**GROUP, "request_id": "join_request_id"},
    ),
    # --- US4: メンバーと権限、通知 ---
    # 一覧はメンバーも見られる。付与と取り消しはオーナーに限る(FR-041)
    Case("GET", "/api/groups/{group_id}/members", members(200), params=GROUP),
    Case(
        "PUT",
        "/api/groups/{group_id}/members/{admin_id}/role",
        owners(200),
        body={"role": "owner"},
        params={**GROUP, "admin_id": "member_id"},
    ),
    # 他の管理者を外すのはオーナーだけ。抜けるのは誰でもできるが、最後のオーナーは抜けられない
    Case(
        "DELETE",
        "/api/groups/{group_id}/members/{admin_id}",
        owners(204),
        params={**GROUP, "admin_id": "member_id"},
    ),
    Case(
        "POST",
        "/api/groups/{group_id}/leave",
        {**members(204), "owner": "last_owner"},
        params=GROUP,
    ),
    Case("GET", "/api/groups/{group_id}/notifications", members(200), params=GROUP),
    # --- US5: 同名の申請 ---
    # 参加申請と違い、メンバーも処理できる(FR-025)
    Case("GET", "/api/groups/{group_id}/name-requests", members(200), params=GROUP),
    Case(
        "POST",
        "/api/groups/{group_id}/name-requests/{request_id}/approve",
        members(200),
        params={**GROUP, "request_id": "name_request_id"},
    ),
    Case(
        "POST",
        "/api/groups/{group_id}/name-requests/{request_id}/reject",
        members(200),
        params={**GROUP, "request_id": "name_request_id"},
    ),
    Case("POST", "/api/device/withdraw", device_only(200)),
    Case("POST", "/api/device/acknowledge", device_only(200)),
    # --- 002: AI との会話 ---
    # 利用者に結びついた端末だけが使える(002 の FR-028)。World の端末はまだ会話を
    # 始めていないので、送信と「おわる」は no_conversation になる
    Case("GET", "/api/chat/conversation", device_only(200)),
    Case("POST", "/api/chat/conversation", device_only(201)),
    Case(
        "POST",
        "/api/chat/conversation/messages",
        device_only("no_conversation"),
        body={"content": "こんにちは"},
    ),
    Case("POST", "/api/chat/conversation/end", device_only("no_conversation")),
    # --- 002: 管理者による会話の閲覧 ---
    # 所属していれば見られる。非所属と申請中には存在を隠す(002 の FR-029、SC-007)
    Case(
        "GET",
        "/api/groups/{group_id}/residents/{resident_id}/conversations",
        members(200),
        params={**GROUP, "resident_id": "resident_id"},
    ),
    Case(
        "GET",
        "/api/groups/{group_id}/residents/{resident_id}/conversations/{conversation_id}",
        members(200),
        params={**GROUP, "resident_id": "resident_id", "conversation_id": "conversation_id"},
    ),
]


class World:
    """6つの立場と、パスに入れる値を用意する。

    1つのグループに、オーナー、メンバー、申請中の管理者、利用者として登録した端末がいる。
    非所属の管理者は、自分のグループを別に持つ(他のグループの情報が見えないことを確かめるため)。
    """

    def __init__(self, factory: Factory, new_client: Callable[[], TestClient]) -> None:
        owner = factory.admin()
        member = factory.admin()
        applicant = factory.admin()
        outsider = factory.admin()

        self.group = factory.group(owner)
        factory.membership(self.group, member, "member")
        join = factory.join_request(self.group, applicant)
        factory.group(outsider, name="よそのグループ")
        admin_entry = factory.issue_admin_code(self.group)

        resident = factory.resident(self.group, "たろう")
        device = factory.device(self.group, resident)
        # 別の端末が「たろう」を入力して、確認待ちになっている
        name_request = factory.name_request(self.group, resident, factory.device(self.group))

        self.clients: dict[str, TestClient] = {
            "anon": new_client(),
            "outsider": factory.login(new_client(), outsider),
            "applicant": factory.login(new_client(), applicant),
            "member": factory.login(new_client(), member),
            "owner": factory.login(new_client(), owner),
            "device": factory.use_device(new_client(), device),
        }
        self.values: dict[str, str] = {
            "group_id": self.group.id,
            "resident_token": factory.entry(self.group, "resident").entry_token,
            "admin_token": admin_entry.entry_token,
            "admin_code": admin_entry.code or "",
            "resident_code": factory.entry(self.group, "resident").code or "",
            "member_id": member.id,
            "resident_id": resident.id,
            "conversation_id": factory.ended_conversation(resident).id,
            "owner_id": owner.id,
            "join_request_id": join.id,
            "name_request_id": name_request.id,
        }

    def path(self, case: Case) -> str:
        values = {name: self.values[key] for name, key in case.params.items()}
        return case.path.format(**values)


def _routes() -> set[tuple[str, str]]:
    # FastAPI 0.162 では include_router したルーターが app.routes に展開されないので、
    # 公開の iter_route_contexts で、実際に登録されたパスを取り出す
    return {
        (method, context.path)
        for context in iter_route_contexts(app.routes)
        if isinstance(context.original_route, APIRoute)
        for method in context.methods or ()
    }


def test_route_listing_is_not_empty() -> None:
    # 取り出し方が FastAPI の更新で壊れると、表との比較が素通りしてしまうので確かめる
    assert ("GET", "/api/auth/me") in _routes()


def test_all_routes_are_in_the_table() -> None:
    covered = {(c.method, c.path) for c in CASES}
    assert _routes() - covered == set(), "権限の表にない API がある"
    assert covered - _routes() == set(), "表にあるが存在しない API がある"


def test_every_case_has_all_roles() -> None:
    for case in CASES:
        assert set(case.expect) == set(ROLES), case.id


@pytest.mark.parametrize(
    ("case", "role"),
    [(c, r) for c in CASES for r in ROLES],
    ids=[f"{c.id} as {r}" for c in CASES for r in ROLES],
)
def test_permission(
    case: Case, role: str, factory: Factory, new_client: Callable[[], TestClient]
) -> None:
    world = World(factory, new_client)
    body = case.body(world.values) if callable(case.body) else case.body
    response = world.clients[role].request(case.method, world.path(case), json=body)

    expected = case.expect[role]
    if isinstance(expected, str):
        assert response.status_code == ERROR_STATUS[expected], response.text
        assert response.json() == {"error": {"code": expected}}
    else:
        assert response.status_code == expected, response.text


def test_device_cookie_does_not_open_admin_apis(
    factory: Factory, new_client: Callable[[], TestClient]
) -> None:
    # 利用者の端末からは、管理者向けの情報を一切取得できない(SC-005)
    world = World(factory, new_client)
    device = world.clients["device"]
    assert device.get("/api/device").json() == {"state": "registered", "name": "たろう"}
    for case in CASES:
        if case.expect["anon"] == "not_authenticated":
            body = case.body(world.values) if callable(case.body) else case.body
            response = device.request(case.method, world.path(case), json=body)
            assert response.status_code == 401, case.id


def test_chat_needs_registered_device(
    factory: Factory, new_client: Callable[[], TestClient], frozen_clock
) -> None:
    # 利用者に結びついていない端末や、有効期間の過ぎた端末では会話できない(002 の FR-028)
    world = World(factory, new_client)
    group = world.group
    resident = factory.resident(group, "じろう")
    unregistered = factory.device(group)
    pending = factory.device(group)
    factory.name_request(group, resident, pending)
    rejected = factory.device(group)
    factory.name_request(group, resident, rejected, status="rejected")
    expiring = factory.device(
        group, factory.resident(group, "さぶろう"), expires_at=frozen_clock.now
    )
    frozen_clock.advance(seconds=1)

    for info in (unregistered, pending, rejected, expiring):
        client = factory.use_device(new_client(), info)
        for method, path in (
            ("GET", "/api/chat/conversation"),
            ("POST", "/api/chat/conversation"),
            ("POST", "/api/chat/conversation/end"),
        ):
            response = client.request(method, path)
            assert response.status_code == 401, (method, path)
            assert response.json() == {"error": {"code": "device_not_found"}}


def test_admin_login_is_not_a_device(
    factory: Factory, new_client: Callable[[], TestClient]
) -> None:
    # 管理者のログインだけでは、利用者の端末として扱わない
    world = World(factory, new_client)
    assert world.clients["owner"].get("/api/device").json() == {"state": "none"}


def test_member_cannot_see_admin_entry(
    factory: Factory, new_client: Callable[[], TestClient]
) -> None:
    # 管理者用の入口はオーナーにのみ見せる(FR-039)。画面で隠すだけでなく API でも返さない
    world = World(factory, new_client)
    group_id = world.values["group_id"]
    member = world.clients["member"].get(f"/api/groups/{group_id}/entries").json()
    owner = world.clients["owner"].get(f"/api/groups/{group_id}/entries").json()
    assert "admin" not in member
    assert "admin" in owner
    assert world.values["admin_token"] not in str(member)


def test_other_group_looks_the_same_as_a_missing_group(
    factory: Factory, new_client: Callable[[], TestClient]
) -> None:
    # 所属していないグループと存在しないグループで、応答に違いがあってはならない(SC-004)。
    # 違いがあると、ID を試して他のグループの存在を確かめられる
    world = World(factory, new_client)
    missing = "00000000-0000-4000-8000-000000000000"
    for role in ("outsider", "applicant"):
        client = world.clients[role]
        for suffix in ("", "/residents", "/entries"):
            other = client.get(f"/api/groups/{world.values['group_id']}{suffix}")
            none = client.get(f"/api/groups/{missing}{suffix}")
            assert other.status_code == none.status_code == 404
            assert other.json() == none.json() == {"error": {"code": "not_found"}}
            assert dict(other.headers) == dict(none.headers)


def test_outsider_and_applicant_cannot_see_residents(
    factory: Factory, new_client: Callable[[], TestClient]
) -> None:
    # 申請中の管理者は、承認されるまで利用者の情報を取得できない(SC-011)
    world = World(factory, new_client)
    path = f"/api/groups/{world.values['group_id']}/residents"
    assert "たろう" in world.clients["owner"].get(path).text
    for role in ("anon", "outsider", "applicant", "device"):
        response = world.clients[role].get(path)
        assert response.status_code in (401, 404), role
        assert "たろう" not in response.text
