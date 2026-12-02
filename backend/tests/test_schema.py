"""マイグレーションとモデルの食い違い、エラーの形の統一を確かめる。"""

from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.models import Base
from tests.conftest import engine


def test_migration_matches_models() -> None:
    with engine.connect() as conn:
        diff = compare_metadata(MigrationContext.configure(conn), Base.metadata)
    assert diff == []


def test_names_and_tokens_are_compared_exactly() -> None:
    # 既定の照合順序では大文字と小文字などを同一視するので、完全一致の列を確かめる(R10)
    with engine.connect() as conn:
        rows = conn.execute(
            text(
                "SELECT table_name, column_name, collation_name FROM information_schema.columns"
                " WHERE table_schema = DATABASE()"
                " AND (table_name, column_name) IN"
                " (('residents','name'), ('group_entries','entry_token'), ('group_entries','code'))"
            )
        ).all()
    assert {r[2] for r in rows} == {"utf8mb4_bin"}
    assert len(rows) == 3


def test_unknown_path_returns_unified_error(client: TestClient) -> None:
    response = client.get("/api/no-such-path")
    assert response.status_code == 404
    assert response.json() == {"error": {"code": "not_found"}}
