"""使えない端末からの送信(005 FR-023、spec の Edge Cases)。

有効期間を過ぎた端末、登録を解除された利用者の端末、Cookie のない端末からの送信は、
401 `device_not_found` にして何も保存しない。画面はこれを受けて 001 の入口の案内を出す。
"""

import uuid
from collections.abc import Callable
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import clock
from app.models import CareGroup, HealthCheck, Resident, Wish
from tests.conftest import DeviceInfo, Factory, FrozenClock


@pytest.fixture
def group(factory: Factory) -> CareGroup:
    return factory.group(factory.admin())


@pytest.fixture
def resident(factory: Factory, group: CareGroup) -> Resident:
    return factory.resident(group, "たろう")


@pytest.fixture
def question_set_id(
    factory: Factory, new_client: Callable[[], TestClient], group: CareGroup
) -> str:
    # 同じグループの別の利用者の端末から、今の版の ID を取る
    helper = factory.use_device(
        new_client(), factory.device(group, factory.resident(group, "はなこ"))
    )
    return helper.get("/api/device/health-questions").json()["question_set_id"]


def health_check_body(question_set_id: str) -> dict:
    return {
        "submission_id": str(uuid.uuid4()),
        "question_set_id": question_set_id,
        "answers": [2, 2, 2],
        "note": "つらいです",
    }


def wish_body() -> dict:
    return {"submission_id": str(uuid.uuid4()), "category": "drink", "note": "お茶"}


def assert_rejected(client: TestClient, question_set_id: str, db: Session) -> None:
    for method, path, payload in (
        ("POST", "/api/device/health-checks", health_check_body(question_set_id)),
        ("GET", "/api/device/health-questions", None),
        ("GET", "/api/device/home", None),
        ("POST", "/api/device/wishes", wish_body()),
    ):
        response = client.request(method, path, json=payload)
        assert response.status_code == 401, path
        assert response.json() == {"error": {"code": "device_not_found"}}, path
    assert db.scalar(select(func.count()).select_from(HealthCheck)) == 0
    assert db.scalar(select(func.count()).select_from(Wish)) == 0


def test_expired_device(
    factory: Factory,
    new_client: Callable[[], TestClient],
    group: CareGroup,
    resident: Resident,
    question_set_id: str,
    frozen_clock: FrozenClock,
    db: Session,
) -> None:
    info = factory.device(group, resident, expires_at=clock.utcnow() + timedelta(minutes=30))
    client = factory.use_device(new_client(), info)
    assert client.get("/api/device/home").status_code == 200

    frozen_clock.advance(minutes=30)
    assert_rejected(client, question_set_id, db)


def test_device_of_removed_resident(
    factory: Factory,
    new_client: Callable[[], TestClient],
    group: CareGroup,
    resident: Resident,
    question_set_id: str,
    db: Session,
) -> None:
    owner = factory.admin()
    factory.membership(group, owner, "owner")
    admin = factory.login(new_client(), owner)
    client = factory.use_device(new_client(), factory.device(group, resident))

    response = admin.delete(f"/api/groups/{group.id}/residents/{resident.id}")
    assert response.status_code == 204
    assert_rejected(client, question_set_id, db)


def test_unregistered_device(
    factory: Factory,
    new_client: Callable[[], TestClient],
    group: CareGroup,
    question_set_id: str,
    db: Session,
) -> None:
    # 入口を開いたが、まだ利用者として登録されていない端末
    info: DeviceInfo = factory.device(group)
    assert_rejected(factory.use_device(new_client(), info), question_set_id, db)


def test_no_cookie(client: TestClient, question_set_id: str, db: Session) -> None:
    assert_rejected(client, question_set_id, db)


def test_admin_login_is_not_a_resident(
    factory: Factory,
    new_client: Callable[[], TestClient],
    group: CareGroup,
    question_set_id: str,
    db: Session,
) -> None:
    owner = factory.admin()
    factory.membership(group, owner, "owner")
    assert_rejected(factory.login(new_client(), owner), question_set_id, db)
