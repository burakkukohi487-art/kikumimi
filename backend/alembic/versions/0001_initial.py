"""初期のテーブルを作る。

管理者、ログイン状態、管理グループ、所属、入口、利用者、端末、参加申請、同名の申請。
利用者名、入口のトークン、コードは utf8mb4_bin で完全一致を比べる(R10)。

Revision ID: 0001
Revises:
Create Date: 2026-11-12
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import mysql

from alembic import op

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """初期のテーブルをすべて作る。"""
    op.create_table(
        "admins",
        sa.Column("id", sa.CHAR(length=36), nullable=False),
        sa.Column("email", sa.String(length=254), nullable=False),
        sa.Column("name", sa.String(length=20), nullable=False),
        sa.Column("password_hash", sa.String(length=255), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_admins")),
        sa.UniqueConstraint("email", name=op.f("uq_admins_email")),
        mysql_charset="utf8mb4",
        mysql_collate="utf8mb4_0900_ai_ci",
        mysql_engine="InnoDB",
    )
    op.create_table(
        "care_groups",
        sa.Column("id", sa.CHAR(length=36), nullable=False),
        sa.Column("name", sa.String(length=50), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_care_groups")),
        mysql_charset="utf8mb4",
        mysql_collate="utf8mb4_0900_ai_ci",
        mysql_engine="InnoDB",
    )
    op.create_table(
        "admin_sessions",
        sa.Column("id", sa.CHAR(length=36), nullable=False),
        sa.Column("admin_id", sa.CHAR(length=36), nullable=False),
        sa.Column("token_hash", sa.CHAR(length=64), nullable=False),
        sa.Column("expires_at", sa.DateTime(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(
            ["admin_id"], ["admins.id"], name=op.f("fk_admin_sessions_admin_id")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_admin_sessions")),
        sa.UniqueConstraint("token_hash", name=op.f("uq_admin_sessions_token_hash")),
        mysql_charset="utf8mb4",
        mysql_collate="utf8mb4_0900_ai_ci",
        mysql_engine="InnoDB",
    )
    op.create_table(
        "group_entries",
        sa.Column("id", sa.CHAR(length=36), nullable=False),
        sa.Column("group_id", sa.CHAR(length=36), nullable=False),
        sa.Column("kind", sa.Enum("resident", "admin", name="entry_kind"), nullable=False),
        sa.Column("entry_token", sa.String(length=43, collation="utf8mb4_bin"), nullable=False),
        sa.Column("code", sa.CHAR(length=6, collation="utf8mb4_bin"), nullable=True),
        sa.Column("expires_at", sa.DateTime(), nullable=True),
        sa.Column("failed_attempts", mysql.TINYINT(), server_default="0", nullable=False),
        sa.Column(
            "disabled_reason",
            sa.Enum("manual", "too_many_failures", name="disabled_reason"),
            nullable=True,
        ),
        sa.Column("code_issued_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(
            ["group_id"], ["care_groups.id"], name=op.f("fk_group_entries_group_id")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_group_entries")),
        sa.UniqueConstraint("code", name=op.f("uq_group_entries_code")),
        sa.UniqueConstraint("entry_token", name=op.f("uq_group_entries_entry_token")),
        sa.UniqueConstraint("group_id", "kind", name=op.f("uq_group_entries_group_id_kind")),
        mysql_charset="utf8mb4",
        mysql_collate="utf8mb4_0900_ai_ci",
        mysql_engine="InnoDB",
    )
    op.create_table(
        "join_requests",
        sa.Column("id", sa.CHAR(length=36), nullable=False),
        sa.Column("group_id", sa.CHAR(length=36), nullable=False),
        sa.Column("admin_id", sa.CHAR(length=36), nullable=False),
        sa.Column(
            "status", sa.Enum("pending", "approved", "rejected", name="join_status"), nullable=False
        ),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("decided_by", sa.CHAR(length=36), nullable=True),
        sa.Column("decided_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(
            ["admin_id"], ["admins.id"], name=op.f("fk_join_requests_admin_id")
        ),
        sa.ForeignKeyConstraint(
            ["decided_by"], ["admins.id"], name=op.f("fk_join_requests_decided_by")
        ),
        sa.ForeignKeyConstraint(
            ["group_id"], ["care_groups.id"], name=op.f("fk_join_requests_group_id")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_join_requests")),
        mysql_charset="utf8mb4",
        mysql_collate="utf8mb4_0900_ai_ci",
        mysql_engine="InnoDB",
    )
    op.create_table(
        "memberships",
        sa.Column("group_id", sa.CHAR(length=36), nullable=False),
        sa.Column("admin_id", sa.CHAR(length=36), nullable=False),
        sa.Column("role", sa.Enum("owner", "member", name="membership_role"), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["admin_id"], ["admins.id"], name=op.f("fk_memberships_admin_id")),
        sa.ForeignKeyConstraint(
            ["group_id"], ["care_groups.id"], name=op.f("fk_memberships_group_id")
        ),
        sa.PrimaryKeyConstraint("group_id", "admin_id", name=op.f("pk_memberships")),
        mysql_charset="utf8mb4",
        mysql_collate="utf8mb4_0900_ai_ci",
        mysql_engine="InnoDB",
    )
    op.create_table(
        "residents",
        sa.Column("id", sa.CHAR(length=36), nullable=False),
        sa.Column("group_id", sa.CHAR(length=36), nullable=False),
        sa.Column("name", sa.String(length=20, collation="utf8mb4_bin"), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(
            ["group_id"], ["care_groups.id"], name=op.f("fk_residents_group_id")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_residents")),
        sa.UniqueConstraint("group_id", "name", name=op.f("uq_residents_group_id_name")),
        mysql_charset="utf8mb4",
        mysql_collate="utf8mb4_0900_ai_ci",
        mysql_engine="InnoDB",
    )
    op.create_table(
        "devices",
        sa.Column("id", sa.CHAR(length=36), nullable=False),
        sa.Column("token_hash", sa.CHAR(length=64), nullable=False),
        sa.Column("resident_id", sa.CHAR(length=36), nullable=True),
        sa.Column("last_entry_id", sa.CHAR(length=36), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(), nullable=False),
        sa.Column("expires_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(
            ["last_entry_id"], ["group_entries.id"], name=op.f("fk_devices_last_entry_id")
        ),
        sa.ForeignKeyConstraint(
            ["resident_id"], ["residents.id"], name=op.f("fk_devices_resident_id")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_devices")),
        sa.UniqueConstraint("resident_id", name=op.f("uq_devices_resident_id")),
        sa.UniqueConstraint("token_hash", name=op.f("uq_devices_token_hash")),
        mysql_charset="utf8mb4",
        mysql_collate="utf8mb4_0900_ai_ci",
        mysql_engine="InnoDB",
    )
    op.create_table(
        "name_requests",
        sa.Column("id", sa.CHAR(length=36), nullable=False),
        sa.Column("group_id", sa.CHAR(length=36), nullable=False),
        sa.Column("resident_id", sa.CHAR(length=36), nullable=False),
        sa.Column("device_id", sa.CHAR(length=36), nullable=False),
        sa.Column(
            "status",
            sa.Enum("pending", "approved", "rejected", "withdrawn", name="name_status"),
            nullable=False,
        ),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("decided_by", sa.CHAR(length=36), nullable=True),
        sa.Column("decided_at", sa.DateTime(), nullable=True),
        sa.Column("acknowledged_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(
            ["decided_by"], ["admins.id"], name=op.f("fk_name_requests_decided_by")
        ),
        sa.ForeignKeyConstraint(
            ["device_id"], ["devices.id"], name=op.f("fk_name_requests_device_id")
        ),
        sa.ForeignKeyConstraint(
            ["group_id"], ["care_groups.id"], name=op.f("fk_name_requests_group_id")
        ),
        sa.ForeignKeyConstraint(
            ["resident_id"], ["residents.id"], name=op.f("fk_name_requests_resident_id")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_name_requests")),
        mysql_charset="utf8mb4",
        mysql_collate="utf8mb4_0900_ai_ci",
        mysql_engine="InnoDB",
    )


def downgrade() -> None:
    """初期のテーブルをすべて消す。外部キーで参照される側を後に消す。"""
    op.drop_table("name_requests")
    op.drop_table("devices")
    op.drop_table("residents")
    op.drop_table("memberships")
    op.drop_table("join_requests")
    op.drop_table("group_entries")
    op.drop_table("admin_sessions")
    op.drop_table("care_groups")
    op.drop_table("admins")
