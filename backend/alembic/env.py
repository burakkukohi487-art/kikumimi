from logging.config import fileConfig

from sqlalchemy import create_engine, pool

from alembic import context
from app.config import get_settings
from app.models import Base

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def _url() -> str:
    """接続先の DB の URL を返す。

    試験は `config.attributes` で専用の DB を渡す。configparser の `%` の扱いを避けるため、
    `set_main_option` ではなく attributes を使う。

    Returns:
        DB の URL。
    """
    return config.attributes.get("database_url") or get_settings().database_url


def run_migrations_offline() -> None:
    """DB に接続せず、SQL を出力する形でマイグレーションを行う。"""
    context.configure(
        url=_url(),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """DB に接続してマイグレーションを行う。

    接続を使い回さないよう `NullPool` にする。マイグレーションは起動時に1回だけ行うためである。
    """
    connectable = create_engine(_url(), poolclass=pool.NullPool)
    with connectable.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
