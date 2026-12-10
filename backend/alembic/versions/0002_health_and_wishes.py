"""体調の記録、要望、毎日の質問のテーブルを作る(005)。

既存のグループには、既定の質問を版1として入れる。

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-10
"""

import uuid
from collections.abc import Sequence
from datetime import UTC, datetime

import sqlalchemy as sa

from alembic import op

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# app.services.health_questions.DEFAULT_QUESTIONS と同じ内容を、ここに直接書く。import すると、
# 後で既定の質問を変えたときに、適用済みのマイグレーションの結果まで変わってしまうため
DEFAULT_QUESTIONS = [
    {
        "text": "体の調子",
        "choices": [
            {"text": "げんき", "negative": False},
            {"text": "ふつう", "negative": False},
            {"text": "つらい", "negative": True},
        ],
    },
    {
        "text": "よく眠れましたか",
        "choices": [
            {"text": "よく眠れた", "negative": False},
            {"text": "ふつう", "negative": False},
            {"text": "眠れなかった", "negative": True},
        ],
    },
    {
        "text": "食欲はありますか",
        "choices": [
            {"text": "ある", "negative": False},
            {"text": "ふつう", "negative": False},
            {"text": "ない", "negative": True},
        ],
    },
]

_TABLE_OPTIONS = {
    "mysql_charset": "utf8mb4",
    "mysql_collate": "utf8mb4_0900_ai_ci",
    "mysql_engine": "InnoDB",
}


def upgrade() -> None:
    """3つのテーブルを作り、既存のグループに既定の質問を入れる。"""
    question_sets = op.create_table(
        "health_question_sets",
        sa.Column("id", sa.CHAR(length=36), nullable=False),
        sa.Column("group_id", sa.CHAR(length=36), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("questions", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("created_by", sa.CHAR(length=36), nullable=True),
        sa.ForeignKeyConstraint(
            ["created_by"], ["admins.id"], name=op.f("fk_health_question_sets_created_by")
        ),
        sa.ForeignKeyConstraint(
            ["group_id"], ["care_groups.id"], name=op.f("fk_health_question_sets_group_id")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_health_question_sets")),
        sa.UniqueConstraint(
            "group_id", "version", name=op.f("uq_health_question_sets_group_id_version")
        ),
        **_TABLE_OPTIONS,
    )
    op.create_table(
        "health_checks",
        sa.Column("id", sa.CHAR(length=36), nullable=False),
        sa.Column("group_id", sa.CHAR(length=36), nullable=False),
        sa.Column("resident_id", sa.CHAR(length=36), nullable=False),
        sa.Column("submission_id", sa.CHAR(length=36), nullable=False),
        sa.Column("question_set_id", sa.CHAR(length=36), nullable=False),
        sa.Column("answers", sa.JSON(), nullable=False),
        sa.Column("has_negative", sa.Boolean(), nullable=False),
        sa.Column("note", sa.String(length=200), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("confirmed_by", sa.CHAR(length=36), nullable=True),
        sa.Column("confirmed_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(
            ["confirmed_by"], ["admins.id"], name=op.f("fk_health_checks_confirmed_by")
        ),
        sa.ForeignKeyConstraint(
            ["group_id"], ["care_groups.id"], name=op.f("fk_health_checks_group_id")
        ),
        sa.ForeignKeyConstraint(
            ["question_set_id"],
            ["health_question_sets.id"],
            name=op.f("fk_health_checks_question_set_id"),
        ),
        sa.ForeignKeyConstraint(
            ["resident_id"], ["residents.id"], name=op.f("fk_health_checks_resident_id")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_health_checks")),
        sa.UniqueConstraint(
            "resident_id", "submission_id", name=op.f("uq_health_checks_resident_id_submission_id")
        ),
        **_TABLE_OPTIONS,
    )
    op.create_index(
        op.f("ix_health_checks_group_id_created_at"),
        "health_checks",
        ["group_id", "created_at"],
    )
    op.create_index(
        op.f("ix_health_checks_group_id_confirmed_at"),
        "health_checks",
        ["group_id", "confirmed_at"],
    )
    op.create_index(
        op.f("ix_health_checks_resident_id_created_at"),
        "health_checks",
        ["resident_id", "created_at"],
    )
    op.create_table(
        "wishes",
        sa.Column("id", sa.CHAR(length=36), nullable=False),
        sa.Column("group_id", sa.CHAR(length=36), nullable=False),
        sa.Column("resident_id", sa.CHAR(length=36), nullable=False),
        sa.Column("submission_id", sa.CHAR(length=36), nullable=False),
        sa.Column(
            "category",
            sa.Enum("talk", "drink", "room_temp", "health", "other", name="wish_category"),
            nullable=False,
        ),
        sa.Column("note", sa.String(length=100), nullable=True),
        sa.Column("status", sa.Enum("open", "done", name="wish_status"), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("done_by", sa.CHAR(length=36), nullable=True),
        sa.Column("done_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(["done_by"], ["admins.id"], name=op.f("fk_wishes_done_by")),
        sa.ForeignKeyConstraint(["group_id"], ["care_groups.id"], name=op.f("fk_wishes_group_id")),
        sa.ForeignKeyConstraint(
            ["resident_id"], ["residents.id"], name=op.f("fk_wishes_resident_id")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_wishes")),
        sa.UniqueConstraint(
            "resident_id", "submission_id", name=op.f("uq_wishes_resident_id_submission_id")
        ),
        **_TABLE_OPTIONS,
    )
    op.create_index(
        op.f("ix_wishes_group_id_status_created_at"),
        "wishes",
        ["group_id", "status", "created_at"],
    )
    op.create_index(
        op.f("ix_wishes_resident_id_created_at"), "wishes", ["resident_id", "created_at"]
    )

    # 既存のグループにも既定の質問を入れる。グループを作るときに入れるようにしたので
    # (services/memberships.py)、ここで入れないと 001 で作ったグループだけ質問がなくなる。
    # ID は UUIDv4 にする。MySQL の UUID() は v1 で、作成時刻などが読み取れるため(001 R8)
    group_ids = op.get_bind().execute(sa.text("SELECT id FROM care_groups")).scalars().all()
    if group_ids:
        now = datetime.now(UTC).replace(tzinfo=None, microsecond=0)
        op.bulk_insert(
            question_sets,
            [
                {
                    "id": str(uuid.uuid4()),
                    "group_id": group_id,
                    "version": 1,
                    "questions": DEFAULT_QUESTIONS,
                    "created_at": now,
                    "created_by": None,
                }
                for group_id in group_ids
            ],
        )


def downgrade() -> None:
    """3つのテーブルを消す。外部キーで参照される側を後に消す。"""
    op.drop_table("wishes")
    op.drop_table("health_checks")
    op.drop_table("health_question_sets")
