"""API の入力と応答の形。

入力の検証の誤りはすべて 422 `validation_error` になる(app/main.py)。
"""

import unicodedata
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    PlainSerializer,
    StrictInt,
)

# 項目の言葉は frontend が持つ(lib/messages.ts)。値は DB の ENUM と同じものを使う
from app.models import WishCategory, WishStatus


def _utc_iso(value: datetime) -> str:
    """日時を、UTC であることが分かる ISO 8601 の文字列にする。

    DB の日時はタイムゾーンを持たない UTC なので、ブラウザが現地時刻と取り違えないよう Z を付ける。

    Args:
        value: タイムゾーンなしの UTC の日時。

    Returns:
        末尾が `Z` の ISO 8601 の文字列。
    """
    return value.replace(tzinfo=UTC).isoformat().replace("+00:00", "Z")


UtcDatetime = Annotated[datetime, PlainSerializer(_utc_iso, return_type=str)]


def _normalize_email(value: str) -> str:
    """メールアドレスを小文字にそろえ、長さを確かめる。

    大文字と小文字だけが違うメールアドレスを別人として登録させない(FR-002)。

    Args:
        value: EmailStr で検証済みのメールアドレス。

    Returns:
        小文字にしたメールアドレス。

    Raises:
        ValueError: 254文字を超える場合。
    """
    value = value.lower()
    if len(value) > 254:
        raise ValueError("メールアドレスは254文字以内")
    return value


def _group_name(value: str) -> str:
    """グループ名を正規化し、長さを確かめる。

    名前(`_short_name`)と同じく、合成済みの形(NFC)にそろえてから数える。画面
    (frontend/src/lib/text.ts)も同じ数え方で長さを確かめるので、そろえないと、濁点が
    分かれた形の文字で画面の確認を通った名前が、ここで拒まれてしまう。

    Args:
        value: 入力されたグループ名。

    Returns:
        NFC にそろえ、前後の空白を除いたグループ名。

    Raises:
        ValueError: 空白を除いて1〜50文字でない場合。
    """
    # str.strip は全角の空白も取り除く
    value = unicodedata.normalize("NFC", value).strip()
    if not 1 <= len(value) <= 50:
        raise ValueError("グループ名は前後の空白を除いて1〜50文字")
    return value


def _short_name(value: str) -> str:
    """利用者や管理者の名前を正規化し、長さを確かめる(R10)。

    Args:
        value: 入力された名前。

    Returns:
        NFC にそろえ、前後の空白を除いた名前。

    Raises:
        ValueError: 空白を除いて1〜20文字でない場合。
    """
    # 見た目が同じ名前を別人として登録させないよう、合成済みの形(NFC)にそろえてから比べる。
    # NFKC にはしない。半角カナと全角カナなどの同一視は要件にないためである(R10)
    value = unicodedata.normalize("NFC", value).strip()
    # len は文字数(コードポイント)を数える。DB の VARCHAR(20) の数え方と同じ
    if not 1 <= len(value) <= 20:
        raise ValueError("名前は前後の空白を除いて1〜20文字")
    return value


def _optional_text(max_length: int) -> Callable[[str | None], str | None]:
    """書かなくてもよい文(自由記入、要望の短い文)の検証を作る(005 research R9)。

    名前(`_short_name`)と同じく NFC にそろえ、前後の空白を除いて文字(コードポイント)で
    数える。画面(frontend/src/lib/text.ts の `textLength`)も同じ数え方で入力を止めるので、
    そろえないと画面で入力できた文がここで拒まれてしまう。

    Args:
        max_length: 文字数の上限。

    Returns:
        省略、`null`、空の文字列、空白だけを None にし、上限を超えれば ValueError を投げる関数。
    """

    def validate(value: str | None) -> str | None:
        if value is None:
            return None
        # str.strip は全角の空白も取り除く
        value = unicodedata.normalize("NFC", value).strip()
        if not value:
            return None
        if len(value) > max_length:
            raise ValueError(f"前後の空白を除いて{max_length}文字以内")
        return value

    return validate


Email = Annotated[EmailStr, AfterValidator(_normalize_email)]
GroupName = Annotated[str, AfterValidator(_group_name)]
ResidentName = Annotated[str, AfterValidator(_short_name)]
# 管理者の名前も、利用者の名前と同じく扱う。重複は許すので、比べ方より見え方をそろえるため(FR-043)
AdminName = Annotated[str, AfterValidator(_short_name)]


class _Input(BaseModel):
    """入力のスキーマの共通の土台。"""

    # 想定外の項目は無視せず拒否し、送信側の誤りに気づけるようにする
    model_config = ConfigDict(extra="forbid")


# ---------- 管理者アカウント ----------


class RegisterRequest(_Input):
    """アカウント登録の入力。"""

    name: AdminName
    email: Email
    password: str = Field(min_length=8, max_length=128)


class LoginRequest(_Input):
    """ログインの入力。

    形式の誤りで 422 を返すと、未登録のメールアドレスの手がかりになりうるので、
    ここでは形式を検証せず、照合の失敗として 401 にする。
    """

    email: str = Field(max_length=1000)
    password: str = Field(max_length=1000)


class AdminOut(BaseModel):
    """ログイン中の管理者。"""

    id: str
    name: str
    email: str


# ---------- グループ ----------


class GroupCreate(_Input):
    """グループ作成の入力。"""

    name: GroupName


class GroupOut(BaseModel):
    """グループと、そこでの自分の役割。"""

    id: str
    name: str
    role: Literal["owner", "member"]


class ResidentOut(BaseModel):
    """利用者一覧の1行。見守りに必要なユーザー名と登録日だけを返す。"""

    id: str
    name: str
    created_at: UtcDatetime


# ---------- 入口とコード ----------

EntryStatus = Literal["not_issued", "active", "expired", "disabled"]


class ResidentEntryOut(BaseModel):
    """利用者用の入口。すべての管理者に見せる。"""

    url: str
    # 展示用のコード入りの入口(FR-042)。コードが有効なときだけ値を持つ
    prefilled_url: str | None
    code: str | None
    status: EntryStatus
    disabled_reason: Literal["manual", "too_many_failures"] | None


class AdminEntryOut(BaseModel):
    """管理者用の入口。オーナーにのみ見せる(FR-039)。"""

    url: str
    code: str | None
    status: EntryStatus
    expires_at: UtcDatetime | None
    disabled_reason: Literal["manual", "too_many_failures"] | None


class EntriesOut(BaseModel):
    """グループの入口の一覧。`admin` はオーナーのときだけ含める。

    メンバーには `admin` のキー自体を返さない(contracts/api.md)。画面は
    キーの有無だけで管理者用の欄を出し分けられる。
    """

    resident: ResidentEntryOut
    admin: AdminEntryOut | None = None


# ---------- 入口からの入力と端末 ----------


class EntryInfoOut(BaseModel):
    """入口の種別。グループ名など、グループを特定できる情報は返さない(FR-040)。"""

    kind: Literal["resident", "admin"]


class ResidentStartRequest(_Input):
    """利用者の利用開始の入力。

    `code` は形式を検証しない。形式の誤りを 422 にすると入力ミスに数えられず、
    総当たりを5回で止める仕組み(FR-035)をすり抜けられるためである。
    """

    name: ResidentName
    code: str


class DeviceStateOut(BaseModel):
    """端末の状態。状態に応じた項目だけを返す(contracts/api.md)。

    確認待ちと却下では、既存の利用者の情報を返さない(FR-030)。
    """

    state: Literal["none", "registered", "pending", "rejected", "unregistered"]
    name: str | None = None
    entry_token: str | None = None


class EntryTokenOut(BaseModel):
    """端末が最後に使った入口。解除の後に、同じ入口の入力画面へ戻すために返す。"""

    entry_token: str


# ---------- 参加申請 ----------


class JoinRequestCreate(_Input):
    """管理者の参加申請の入力。

    利用者の入力と同じく、`code` は形式を検証しない。形式の誤りも入力ミスに数えるためである。
    """

    code: str


class JoinResultOut(BaseModel):
    """参加申請の結果。申請者には、グループ名と状態だけを返す。"""

    group_name: str
    status: Literal["pending", "already_member"]


class JoinStatusOut(BaseModel):
    """管理者用の入口での、コードを入力する前の自分の状態(FR-045)。

    所属も申請もしていない管理者には、グループ名を返さない(FR-040)。入口の URL を
    知っただけでは、どのグループのものかが分からないようにするためである。
    """

    status: Literal["already_member", "pending", "none"]
    group_name: str | None = None
    # 参加済みのときだけ返し、画面がグループへのリンクを出せるようにする
    group_id: str | None = None


class MyJoinRequestOut(BaseModel):
    """自分が出した参加申請。グループ名と状態のほかは、グループの情報を返さない。"""

    id: str
    group_name: str
    status: Literal["pending", "approved", "rejected"]
    created_at: UtcDatetime


class JoinRequestOut(BaseModel):
    """オーナーが処理する、未処理の参加申請。

    名前は重複しうるので、誰の申請かはメールアドレスも合わせて見分ける。
    """

    id: str
    name: str
    email: str
    created_at: UtcDatetime


class NameRequestOut(BaseModel):
    """管理者が処理する、未処理の同名の申請。入力された名前と申請日時だけを返す。"""

    id: str
    name: str
    created_at: UtcDatetime


# ---------- メンバーと権限 ----------


class MemberOut(BaseModel):
    """グループに所属する管理者。名前は重複しうるので、メールアドレスも返す。"""

    admin_id: str
    name: str
    email: str
    role: Literal["owner", "member"]


class RoleUpdate(_Input):
    """役割の変更の入力。"""

    role: Literal["owner", "member"]


# ---------- 通知 ----------


class NotificationsOut(BaseModel):
    """管理画面に出す通知。専用のテーブルは持たず、未処理の件数などから導出する(R9)。"""

    pending_join_requests: int
    pending_name_requests: int
    disabled_entries: list[Literal["resident", "admin"]]
    # 005: 要望は誰でも対応できるので、オーナーとメンバーに同じ実数を返す(FR-015)
    open_wishes: int
    # 005: すべての記録を通知する(FR-015)。マイナスの答えを含むものは画面で目立たせる
    unconfirmed_health_checks: int
    unconfirmed_negative_health_checks: int


# ---------- 005: 利用者の端末からの体調の記録 ----------

HealthNote = Annotated[str | None, AfterValidator(_optional_text(200))]


class DeviceQuestionOut(BaseModel):
    """利用者に見せる質問1つ。

    どの答えがマイナスかは返さない。端末に知らせると、送信内容を書き換えて職員への
    通知を逃れる手がかりになるためである(005 research R3)。
    """

    text: str
    choices: list[str]


class DeviceHealthQuestionsOut(BaseModel):
    """利用者が答える質問の一式。送るときに `question_set_id` を添えてもらう。"""

    question_set_id: str
    questions: list[DeviceQuestionOut]


class HealthCheckCreate(_Input):
    """体調の記録の入力(005 contracts/api.md)。

    答えは番号だけを受け取り、言葉とマイナスかどうかは backend が版から写す(research R3)。
    """

    # 画面が入力を始めるときに作る。同じ値の再送を1回分として扱う(research R4)
    submission_id: UUID
    question_set_id: str = Field(max_length=36)
    # "1" や true を番号として受け取らない。送信側の誤りを、別の答えとして保存しないため
    answers: list[StrictInt]
    note: HealthNote = None


class HealthCheckCreatedOut(BaseModel):
    """保存した記録。画面は `has_negative` で「職員さんにお知らせしました」を出す(FR-006)。"""

    id: str
    has_negative: bool


# ---------- 005: 要望 ----------

WishNote = Annotated[str | None, AfterValidator(_optional_text(100))]


class PersonRef(BaseModel):
    """一覧の行に添える、利用者や管理者の ID と名前。"""

    id: str
    name: str


class WishCreate(_Input):
    """利用者の端末からの要望の送信(FR-007、FR-026)。

    `submission_id` は画面が入力を始めるときに作り、送り直しても同じ値を使う。
    同じ値が重ねて届いたら1回分だけ保存する(FR-019、research R4)。
    """

    submission_id: UUID
    category: WishCategory
    note: WishNote = None


class WishCreatedOut(BaseModel):
    """要望の送信の応答。"""

    id: str


class DeviceWishOut(BaseModel):
    """利用者の画面に出す、自分の要望(FR-027)。

    対応した管理者は返さない。利用者に必要なのは、届いたか対応されたかだけである。
    """

    id: str
    category: WishCategory
    note: str | None
    status: WishStatus
    created_at: UtcDatetime


class DeviceHomeOut(BaseModel):
    """利用者の `/home` に出す状態(005 FR-005、FR-027)。"""

    # 今日(日本時間)の体調の記録が済んでいるか
    checked_today: bool
    # 24時間以内に送った要望。新しい順
    wishes: list[DeviceWishOut]


class WishOut(BaseModel):
    """管理画面の要望の1行。"""

    id: str
    resident: PersonRef
    category: WishCategory
    note: str | None
    status: WishStatus
    created_at: UtcDatetime
    done_by: PersonRef | None
    done_at: UtcDatetime | None


class WishPageOut(BaseModel):
    """要望の一覧の1ページ(research R8)。"""

    items: list[WishOut]
    has_more: bool
