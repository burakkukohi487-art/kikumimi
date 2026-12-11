"""使えない端末からの送信(005 FR-023、spec の Edge Cases)。

有効期間を過ぎた端末、登録を解除された利用者の端末、Cookie のない端末からの送信は
401 `device_not_found` にし、何も保存しない。画面はこれを受けて 001 の入口の案内へ移る。
"""

import uuid
from collections.abc import Callable
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import clock
from app.models import Wish
from tests.conftest import Factory


def wish_body() -> dict:
    return {"submission_id": str(uuid.uuid4()), "category": "drink", "note": "お茶"}


@pytest.fixture
def unusable_device(
    request: pytest.FixtureRequest, factory: Factory, new_client: Callable[[], TestClient]
) -> TestClient:
    """使えなくなった端末のクライアントを、試験の引数の種類に応じて作る。"""
    group = factory.group(factory.admin())
    resident = factory.resident(group, "たろう")
    kind = request.param
    if kind == "expired":
        info = factory.device(group, resident, expires_at=clock.utcnow() - timedelta(seconds=1))
        return factory.use_device(new_client(), info)
    if kind == "removed":
        # 登録を解除された利用者の端末は、未登録の端末として残る
        return factory.use_device(new_client(), factory.device(group))
    return new_client()


@pytest.mark.parametrize("unusable_device", ["expired", "removed", "no_cookie"], indirect=True)
def test_wish_is_not_saved(unusable_device: TestClient, db: Session) -> None:
    response = unusable_device.post("/api/device/wishes", json=wish_body())

    assert response.status_code == 401
    assert response.json() == {"error": {"code": "device_not_found"}}
    assert db.scalar(select(func.count()).select_from(Wish)) == 0


@pytest.mark.parametrize("unusable_device", ["expired", "removed", "no_cookie"], indirect=True)
def test_home_is_not_shown(unusable_device: TestClient) -> None:
    response = unusable_device.get("/api/device/home")

    assert response.status_code == 401
    assert response.json() == {"error": {"code": "device_not_found"}}


def test_resident_removed_after_opening_the_form(
    factory: Factory, new_client: Callable[[], TestClient], db: Session
) -> None:
    # 要望の画面を開いている間に登録を解除されても、送信は受け付けない
    owner = factory.admin()
    group = factory.group(owner)
    resident = factory.resident(group, "たろう")
    device = factory.use_device(new_client(), factory.device(group, resident))
    admin = factory.login(new_client(), owner)

    assert admin.delete(f"/api/groups/{group.id}/residents/{resident.id}").status_code == 204
    response = device.post("/api/device/wishes", json=wish_body())

    assert response.status_code == 401
    assert response.json() == {"error": {"code": "device_not_found"}}
    assert db.scalar(select(func.count()).select_from(Wish)) == 0
