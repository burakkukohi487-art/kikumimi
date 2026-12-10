"""DB のテーブル定義。

列と制約の根拠は specs/001-admin-auth/data-model.md と specs/002-ai-chat/data-model.md を参照。
ID は UUIDv4、日時はタイムゾーンなしの UTC で保存する。
"""

import uuid
from datetime import datetime
from typing import Literal

from sqlalchemy import (
    CHAR,
    Boolean,
    DateTime,
    Enum,
    ForeignKey,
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
EndReason = Literal["resident", "idle"]
MessageRole = Literal["resident", "ai"]
MessageKind = Literal["message", "greeting", "farewell"]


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


class Conversation(Base):
    """利用者と AI の1回の会話(specs/002-ai-chat/data-model.md)。"""

    __tablename__ = "conversations"
    __table_args__ = TABLE_ARGS

    id: Mapped[str] = mapped_column(CHAR(36), primary_key=True, default=new_id)
    resident_id: Mapped[str] = mapped_column(CHAR(36), ForeignKey("residents.id"))
    # 終わっていない間は resident_id と同じ値、終えたら NULL にする。MySQL には条件付きの
    # UNIQUE がないので、この列の UNIQUE で「利用者ごとに終わっていない会話は1つ」を
    # 構造で保証する(FR-007)。NULL どうしは重複とみなされない
    open_resident_id: Mapped[str | None] = mapped_column(CHAR(36), unique=True)
    started_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    # 最後にメッセージを保存した時刻。無操作で終える判定に使う(FR-006、C8)
    last_activity_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime)
    end_reason: Mapped[EndReason | None] = mapped_column(
        Enum("resident", "idle", name="conversation_end_reason")
    )
    # 返事を作っている間だけ値を持つ。1台の端末が同時に送れる要求を1つにするため(FR-019、C6)
    generating_since: Mapped[datetime | None] = mapped_column(DateTime)


class ConversationMessage(Base):
    """会話の中の1回の発言。"""

    __tablename__ = "conversation_messages"
    __table_args__ = (UniqueConstraint("conversation_id", "seq"), TABLE_ARGS)

    id: Mapped[str] = mapped_column(CHAR(36), primary_key=True, default=new_id)
    conversation_id: Mapped[str] = mapped_column(CHAR(36), ForeignKey("conversations.id"))
    # 日時は秒までなので、同じ秒の利用者のメッセージと返事の順を決めるために持つ
    seq: Mapped[int] = mapped_column(Integer)
    role: Mapped[MessageRole] = mapped_column(Enum("resident", "ai", name="message_role"))
    # greeting と farewell は決まった文(C9)。往復数と推論に渡す履歴は message だけで数える
    kind: Mapped[MessageKind] = mapped_column(
        Enum("message", "greeting", "farewell", name="message_kind")
    )
    content: Mapped[str] = mapped_column(String(1000))
    # 推論が途中で失敗し、返事が途中までのときに True
    interrupted: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
