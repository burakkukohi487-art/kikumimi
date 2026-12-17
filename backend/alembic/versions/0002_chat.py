"""AI との会話のテーブルを作る。

会話とメッセージ(specs/002-ai-chat/data-model.md)。緊急アラートのテーブルは 004 で足す。

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-03
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """会話とメッセージのテーブルを作る。"""
    op.create_table(
        "conversations",
        sa.Column("id", sa.CHAR(length=36), nullable=False),
        sa.Column("resident_id", sa.CHAR(length=36), nullable=False),
        sa.Column("open_resident_id", sa.CHAR(length=36), nullable=True),
        sa.Column("started_at", sa.DateTime(), nullable=False),
        sa.Column("last_activity_at", sa.DateTime(), nullable=False),
        sa.Column("ended_at", sa.DateTime(), nullable=True),
        sa.Column(
            "end_reason",
            sa.Enum("resident", "idle", name="conversation_end_reason"),
            nullable=True,
        ),
        sa.Column("generating_since", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(
            ["resident_id"], ["residents.id"], name=op.f("fk_conversations_resident_id")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_conversations")),
        sa.UniqueConstraint("open_resident_id", name=op.f("uq_conversations_open_resident_id")),
        mysql_charset="utf8mb4",
        mysql_collate="utf8mb4_0900_ai_ci",
        mysql_engine="InnoDB",
    )
    op.create_table(
        "conversation_messages",
        sa.Column("id", sa.CHAR(length=36), nullable=False),
        sa.Column("conversation_id", sa.CHAR(length=36), nullable=False),
        sa.Column("seq", sa.Integer(), nullable=False),
        sa.Column("role", sa.Enum("resident", "ai", name="message_role"), nullable=False),
        sa.Column(
            "kind",
            sa.Enum("message", "greeting", "farewell", name="message_kind"),
            nullable=False,
        ),
        sa.Column("content", sa.String(length=1000), nullable=False),
        sa.Column("interrupted", sa.Boolean(), server_default="0", nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(
            ["conversation_id"],
            ["conversations.id"],
            name=op.f("fk_conversation_messages_conversation_id"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_conversation_messages")),
        sa.UniqueConstraint(
            "conversation_id", "seq", name=op.f("uq_conversation_messages_conversation_id_seq")
        ),
        mysql_charset="utf8mb4",
        mysql_collate="utf8mb4_0900_ai_ci",
        mysql_engine="InnoDB",
    )


def downgrade() -> None:
    """会話のテーブルを消す。外部キーで参照される側を後に消す。"""
    op.drop_table("conversation_messages")
    op.drop_table("conversations")
