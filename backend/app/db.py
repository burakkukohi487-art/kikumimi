"""DB の接続とリクエストごとの Session。"""

from collections.abc import Iterator

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.config import get_settings


def make_engine(url: str) -> Engine:
    """DB の engine を作る。

    分離レベルは READ COMMITTED にする。MySQL 既定の REPEATABLE READ では、
    行ロックの前にログインの確認などで読んだ時点のスナップショットのまま判定が進み、
    `SELECT ... FOR UPDATE` でロックを待った後も、別のトランザクションが確定した
    同名の利用者やオーナーの人数が見えないためである(R7)。

    Args:
        url: SQLAlchemy の接続 URL。

    Returns:
        作成した engine。
    """
    return create_engine(
        url,
        isolation_level="READ COMMITTED",
        # MySQL は一定時間使わない接続を切るので、使う前に生きているか確かめる
        pool_pre_ping=True,
    )


engine = make_engine(get_settings().database_url)

# commit の後も取得済みの値を応答に使えるよう、expire_on_commit を無効にする
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)


def get_db() -> Iterator[Session]:
    """リクエストごとの Session を返す FastAPI の依存。

    Yields:
        リクエストの間だけ使う Session。終わると閉じ、commit していない変更は破棄される。
    """
    with SessionLocal() as session:
        yield session
