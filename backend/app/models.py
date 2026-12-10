"""DB のテーブル定義。

列と制約の根拠は specs/001-admin-auth/data-model.md と
specs/005-health-requests/data-model.md を参照。
ID は UUIDv4、日時はタイムゾーンなしの UTC で保存する。
"""

import uuid
from datetime import datetime
from typing import Any, Literal

from sqlalchemy import (
    CHAR,
    JSON,
    Boolean,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    String,
    UniqueConstraint,
)
from sqlalchemy.dialects.mysql import TINYINT
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

from app import clock

# マイグレーションと制約名を一致させるため、名前の付け方を固定する
NAMING_CONVENTION = {
    "ix": "ix_%(table_name)s_%(column_0_N_name)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s",
    "pk": "pk_%(table_name)s",
}

TABLE_ARGS = {
    "mysql_engine": "InnoDB",
    "mysql_charset": "utf8mb4",
    "mysql_collate": "utf8mb4_0900_ai_ci",
}

# トークンとコードは大文字と小文字を区別して比較する。既定の照合順序のままだと、
# 大文字と小文字だけが違うトークンでも一致してしまう
BINARY = "utf8mb4_bin"

Role = Literal["owner", "member"]
EntryKind = Literal["resident", "admin"]
DisabledReason = Literal["manual", "too_many_failures"]
JoinStatus = Literal["pending", "approved", "rejected"]
NameStatus = Literal["pending", "approved", "rejected", "withdrawn"]
WishCategory = Literal["talk", "drink", "room_temp", "health", "other"]
WishStatus = Literal["open", "done"]


def new_id() -> str:
    """新しい ID を返す。

    連番では件数や他のグループの ID を推測されるので、UUIDv4 にする(R8)。

    Returns:
        UUIDv4 の文字列。
    """
    return str(uuid.uuid4())


def _now() -> datetime:
    """列の既定値に使う現在時刻を返す。

    `datetime.now` を直接使わず `clock` を通すのは、試験で時刻を差し替えるためである。

    Returns:
        タイムゾーンなしの UTC の現在時刻。
    """
    return clock.utcnow()


class Base(DeclarativeBase):
    """全テーブルの基底クラス。"""

    metadata = MetaData(naming_convention=NAMING_CONVENTION)


class Admin(Base):
    """管理者(介護職員や家族)。"""

    __tablename__ = "admins"
    __table_args__ = TABLE_ARGS

    id: Mapped[str] = mapped_column(CHAR(36), primary_key=True, default=new_id)
    email: Mapped[str] = mapped_column(String(254), unique=True)
    # 同じグループの管理者に見せる名前(ニックネーム)。同じ名前の人がいても登録できる
    # ようにし、見分けはメールアドレスで行う(FR-043)
    name: Mapped[str] = mapped_column(String(20))
    password_hash: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class AdminSession(Base):
    """管理者のログイン状態。

    トークンそのものは保存せず、SHA-256 のハッシュだけを持つ。DB が漏れても
    そのままではログインに使えないようにするためである。
    """

    __tablename__ = "admin_sessions"
    __table_args__ = TABLE_ARGS

    id: Mapped[str] = mapped_column(CHAR(36), primary_key=True, default=new_id)
    admin_id: Mapped[str] = mapped_column(CHAR(36), ForeignKey("admins.id"))
    token_hash: Mapped[str] = mapped_column(CHAR(64), unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)

    admin: Mapped[Admin] = relationship()


class CareGroup(Base):
    """管理グループ。`GROUPS` は MySQL の予約語なので、この名前にする。"""

    __tablename__ = "care_groups"
    __table_args__ = TABLE_ARGS

    id: Mapped[str] = mapped_column(CHAR(36), primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(String(50))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class Membership(Base):
    """管理者とグループの所属。複合 PK で重複した所属を防ぐ(FR-013)。"""

    __tablename__ = "memberships"
    __table_args__ = TABLE_ARGS

    group_id: Mapped[str] = mapped_column(
        CHAR(36), ForeignKey("care_groups.id"), primary_key=True
    )
    admin_id: Mapped[str] = mapped_column(CHAR(36), ForeignKey("admins.id"), primary_key=True)
    role: Mapped[Role] = mapped_column(Enum("owner", "member", name="membership_role"))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)

    admin: Mapped[Admin] = relationship()
    group: Mapped[CareGroup] = relationship()


class GroupEntry(Base):
    """グループの入口と、そこで受け付ける現在のコード。

    グループと種別ごとに1行だけ持ち、再発行では行を上書きする。これにより
    「種別ごとに有効なコードは最大1つ」(FR-011、FR-014)が構造で保証される(R6)。
    """

    __tablename__ = "group_entries"
    __table_args__ = (UniqueConstraint("group_id", "kind"), TABLE_ARGS)

    id: Mapped[str] = mapped_column(CHAR(36), primary_key=True, default=new_id)
    group_id: Mapped[str] = mapped_column(CHAR(36), ForeignKey("care_groups.id"))
    kind: Mapped[EntryKind] = mapped_column(Enum("resident", "admin", name="entry_kind"))
    entry_token: Mapped[str] = mapped_column(String(43, collation=BINARY), unique=True)
    # 管理者が画面で再確認できるよう平文で保存する(R6)。UNIQUE で他のコードとの重複を防ぐ
    code: Mapped[str | None] = mapped_column(CHAR(6, collation=BINARY), unique=True)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime)
    failed_attempts: Mapped[int] = mapped_column(TINYINT, default=0, server_default="0")
    disabled_reason: Mapped[DisabledReason | None] = mapped_column(
        Enum("manual", "too_many_failures", name="disabled_reason")
    )
    code_issued_at: Mapped[datetime | None] = mapped_column(DateTime)

    group: Mapped[CareGroup] = relationship()


class Resident(Base):
    """利用者(要介護者)。パスワードを持たない。"""

    __tablename__ = "residents"
    __table_args__ = (UniqueConstraint("group_id", "name"), TABLE_ARGS)

    id: Mapped[str] = mapped_column(CHAR(36), primary_key=True, default=new_id)
    group_id: Mapped[str] = mapped_column(CHAR(36), ForeignKey("care_groups.id"))
    # 既定の照合順序は大文字と小文字やかなの違いを同一視しうるので、完全一致で比べる(R10)
    name: Mapped[str] = mapped_column(String(20, collation=BINARY))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class Device(Base):
    """利用者の端末の記憶。

    `resident_id` の UNIQUE で、端末と利用者の1対1を保証する(FR-020)。
    """

    __tablename__ = "devices"
    __table_args__ = TABLE_ARGS

    id: Mapped[str] = mapped_column(CHAR(36), primary_key=True, default=new_id)
    token_hash: Mapped[str] = mapped_column(CHAR(64), unique=True)
    resident_id: Mapped[str | None] = mapped_column(
        CHAR(36), ForeignKey("residents.id"), unique=True
    )
    # 切り替えや解除の後に、同じグループの入口の入力画面へ戻すために持つ
    last_entry_id: Mapped[str] = mapped_column(CHAR(36), ForeignKey("group_entries.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    # 展示用の有効期間。作成時に決め、あとから延長しない(FR-019)。NULL は期限なし
    expires_at: Mapped[datetime | None] = mapped_column(DateTime)

    resident: Mapped[Resident | None] = relationship()
    last_entry: Mapped[GroupEntry] = relationship()


class JoinRequest(Base):
    """管理者のグループへの参加申請。"""

    __tablename__ = "join_requests"
    __table_args__ = TABLE_ARGS

    id: Mapped[str] = mapped_column(CHAR(36), primary_key=True, default=new_id)
    group_id: Mapped[str] = mapped_column(CHAR(36), ForeignKey("care_groups.id"))
    admin_id: Mapped[str] = mapped_column(CHAR(36), ForeignKey("admins.id"))
    status: Mapped[JoinStatus] = mapped_column(
        Enum("pending", "approved", "rejected", name="join_status")
    )
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    decided_by: Mapped[str | None] = mapped_column(CHAR(36), ForeignKey("admins.id"))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime)

    admin: Mapped[Admin] = relationship(foreign_keys=[admin_id])
    group: Mapped[CareGroup] = relationship()


class NameRequest(Base):
    """登録済みの名前が別の端末から入力されたときの申請。"""

    __tablename__ = "name_requests"
    __table_args__ = TABLE_ARGS

    id: Mapped[str] = mapped_column(CHAR(36), primary_key=True, default=new_id)
    group_id: Mapped[str] = mapped_column(CHAR(36), ForeignKey("care_groups.id"))
    resident_id: Mapped[str] = mapped_column(CHAR(36), ForeignKey("residents.id"))
    device_id: Mapped[str] = mapped_column(CHAR(36), ForeignKey("devices.id"))
    status: Mapped[NameStatus] = mapped_column(
        Enum("pending", "approved", "rejected", "withdrawn", name="name_status")
    )
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    decided_by: Mapped[str | None] = mapped_column(CHAR(36), ForeignKey("admins.id"))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime)
    # 却下の案内を、端末が別の名前を送信する直前に確認済みにする。開き直しても案内を消さないため
    acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime)

    resident: Mapped[Resident] = relationship()


class HealthQuestionSet(Base):
    """グループの毎日の質問の一式(005 research R2)。

    保存のたびに版を1つ上げた行を足し、古い行は変えない。利用者が答えている途中で
    質問が変わっても、利用者が見ていた版で記録を保存できるようにするためである。
    `(group_id, version)` の UNIQUE で、同じ版から同時に保存しても片方だけが成功する。
    """

    __tablename__ = "health_question_sets"
    __table_args__ = (UniqueConstraint("group_id", "version"), TABLE_ARGS)

    id: Mapped[str] = mapped_column(CHAR(36), primary_key=True, default=new_id)
    group_id: Mapped[str] = mapped_column(CHAR(36), ForeignKey("care_groups.id"))
    version: Mapped[int] = mapped_column(Integer)
    # [{"text": 質問, "choices": [{"text": 答え, "negative": bool}]}]。個々の質問では
    # 検索しないので、一式の置き換えで済むよう JSON にまとめる
    questions: Mapped[list[dict[str, Any]]] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    # 既定の質問(版1)は管理者が作ったものではないので NULL
    created_by: Mapped[str | None] = mapped_column(CHAR(36), ForeignKey("admins.id"))


class HealthCheck(Base):
    """利用者が送った体調の記録。自由記入(`note`)も含む。"""

    __tablename__ = "health_checks"
    __table_args__ = (
        # 同じ送信が重ねて届いても1回分だけ保存する(FR-019、005 research R4)
        UniqueConstraint("resident_id", "submission_id"),
        Index(None, "group_id", "created_at"),
        Index(None, "group_id", "confirmed_at"),
        Index(None, "resident_id", "created_at"),
        TABLE_ARGS,
    )

    id: Mapped[str] = mapped_column(CHAR(36), primary_key=True, default=new_id)
    # 利用者のグループは residents からも分かるが、一覧と通知をグループで数えるために持つ
    group_id: Mapped[str] = mapped_column(CHAR(36), ForeignKey("care_groups.id"))
    resident_id: Mapped[str] = mapped_column(CHAR(36), ForeignKey("residents.id"))
    submission_id: Mapped[str] = mapped_column(CHAR(36))
    question_set_id: Mapped[str] = mapped_column(
        CHAR(36), ForeignKey("health_question_sets.id")
    )
    # [{"question": 質問, "answer": 答え, "negative": bool}]。送った時点の言葉を写して残し、
    # 後で質問を変えても記録の表示が変わらないようにする(FR-031)
    answers: Mapped[list[dict[str, Any]]] = mapped_column(JSON)
    # 絞り込みと通知で数えるために、マイナスの答えを含むかを列にも持つ
    has_negative: Mapped[bool] = mapped_column(Boolean)
    note: Mapped[str | None] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    confirmed_by: Mapped[str | None] = mapped_column(CHAR(36), ForeignKey("admins.id"))
    # NULL なら未確認。すべての記録を未確認で保存する(FR-006)
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime)

    resident: Mapped[Resident] = relationship()
    confirmer: Mapped[Admin | None] = relationship(foreign_keys=[confirmed_by])


class Wish(Base):
    """利用者が職員に送った要望。

    001 の申請(`requests`)と取り違えないよう、要望は wish と呼ぶ(005 research R1)。
    """

    __tablename__ = "wishes"
    __table_args__ = (
        UniqueConstraint("resident_id", "submission_id"),
        Index(None, "group_id", "status", "created_at"),
        Index(None, "resident_id", "created_at"),
        TABLE_ARGS,
    )

    id: Mapped[str] = mapped_column(CHAR(36), primary_key=True, default=new_id)
    group_id: Mapped[str] = mapped_column(CHAR(36), ForeignKey("care_groups.id"))
    resident_id: Mapped[str] = mapped_column(CHAR(36), ForeignKey("residents.id"))
    submission_id: Mapped[str] = mapped_column(CHAR(36))
    category: Mapped[WishCategory] = mapped_column(
        Enum("talk", "drink", "room_temp", "health", "other", name="wish_category")
    )
    note: Mapped[str | None] = mapped_column(String(100))
    status: Mapped[WishStatus] = mapped_column(Enum("open", "done", name="wish_status"))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    done_by: Mapped[str | None] = mapped_column(CHAR(36), ForeignKey("admins.id"))
    done_at: Mapped[datetime | None] = mapped_column(DateTime)

    resident: Mapped[Resident] = relationship()
    doer: Mapped[Admin | None] = relationship(foreign_keys=[done_by])
