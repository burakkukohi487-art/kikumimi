"""AI との会話の開始、終了、無操作の判定、履歴(specs/002-ai-chat/data-model.md)。"""

from datetime import datetime, timedelta

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import clock, errors
from app.chat.llm import ChatTurn
from app.chat.prompts import FAREWELL, greeting
from app.config import get_settings
from app.errors import ApiError
from app.models import Conversation, ConversationMessage, Resident
from app.schemas import (
    ChatMessageOut,
    ConversationDetailOut,
    ConversationListOut,
    ConversationOut,
    ConversationResidentOut,
    ConversationSummaryOut,
)

# 返事を作っている印(generating_since)を、この時間を過ぎたら取り直せるようにする。
# backend が返事の途中で止まり、印を外し忘れても、その会話が送れなくなり続けないため(C6)
GENERATION_STALE_AFTER = timedelta(seconds=120)

# 推論に渡す履歴の往復数。FR-003 は少なくとも10往復を求める。12往復でも
# OLLAMA_CONTEXT_LENGTH(8192)に収まる(C7)
HISTORY_TURNS = 12


def _idle_limit() -> timedelta:
    """無操作で会話を終えるまでの時間を返す(FR-006)。"""
    return timedelta(minutes=get_settings().conversation_idle_minutes)


def is_generating(conversation: Conversation, now: datetime) -> bool:
    """返事を作っている途中か判定する。

    Args:
        conversation: 会話。
        now: 現在時刻。

    Returns:
        印があり、取り直せる時間を過ぎていなければ True。
    """
    since = conversation.generating_since
    return since is not None and now - since < GENERATION_STALE_AFTER


def end_if_idle(conversation: Conversation) -> bool:
    """無操作の時間を過ぎた会話を終える。commit は呼び出し側で行う。

    定期的に動く仕組みを作らず、会話を読む・書くときに判定する(C8)。終了時刻は判定した
    時刻ではなく、最後のメッセージから無操作の時間が過ぎた時刻にする。管理者が一覧を
    開いた時刻で終わり方が変わらないようにするためである。

    Args:
        conversation: 終わっていない会話。

    Returns:
        終えたら True。
    """
    now = clock.utcnow()
    if is_generating(conversation, now):
        # 返事を作っている間は終えない。推論が混んでいて時間がかかっても会話を切らないため
        return False
    if now - conversation.last_activity_at < _idle_limit():
        return False
    conversation.ended_at = conversation.last_activity_at + _idle_limit()
    conversation.end_reason = "idle"
    conversation.open_resident_id = None
    return True


def get_open_conversation(db: Session, resident: Resident) -> Conversation | None:
    """利用者の終わっていない会話を返す。

    無操作で終えるべき会話は、終えてから None を返す。

    Args:
        db: DB の Session。
        resident: 利用者。

    Returns:
        終わっていない会話。なければ None。
    """
    conversation = db.scalar(
        select(Conversation).where(Conversation.open_resident_id == resident.id)
    )
    if conversation is not None and end_if_idle(conversation):
        db.commit()
        return None
    return conversation


def next_seq(db: Session, conversation_id: str) -> int:
    """会話の次のメッセージの順番を返す。会話の行をロックしてから呼ぶ。"""
    last = db.scalar(
        select(func.max(ConversationMessage.seq)).where(
            ConversationMessage.conversation_id == conversation_id
        )
    )
    return (last or 0) + 1


def start_conversation(db: Session, resident: Resident) -> tuple[Conversation, bool]:
    """会話を始める。終わっていない会話があれば、新しく作らずにそれを返す(FR-007)。

    Args:
        db: DB の Session。
        resident: 利用者。

    Returns:
        会話と、新しく作ったかどうか。
    """
    existing = get_open_conversation(db, resident)
    if existing is not None:
        return existing, False
    now = clock.utcnow()
    conversation = Conversation(
        resident_id=resident.id,
        open_resident_id=resident.id,
        started_at=now,
        last_activity_at=now,
    )
    db.add(conversation)
    db.flush()
    db.add(
        ConversationMessage(
            conversation_id=conversation.id,
            seq=1,
            role="ai",
            kind="greeting",
            content=greeting(resident.name),
            created_at=now,
        )
    )
    try:
        db.commit()
    except IntegrityError:
        # 別のタブから同時に始めた。open_resident_id の UNIQUE で片方だけが作られるので、
        # 作られたほうを返す
        db.rollback()
        existing = get_open_conversation(db, resident)
        if existing is None:
            raise
        return existing, False
    return conversation, True


def _lock_open_conversation(db: Session, resident: Resident) -> Conversation:
    """利用者の終わっていない会話の行をロックして返す。

    Raises:
        ApiError: 409 `no_conversation`(ない、または無操作で終えた)。
    """
    conversation = db.scalar(
        select(Conversation)
        .where(Conversation.open_resident_id == resident.id)
        .with_for_update()
    )
    if conversation is None:
        db.rollback()
        raise ApiError(409, errors.NO_CONVERSATION)
    if end_if_idle(conversation):
        db.commit()
        raise ApiError(409, errors.NO_CONVERSATION)
    return conversation


def end_conversation(db: Session, resident: Resident) -> ConversationMessage:
    """「おわる」で会話を終え、お別れを保存する(FR-005)。

    Args:
        db: DB の Session。
        resident: 利用者。

    Returns:
        お別れのメッセージ。

    Raises:
        ApiError: 409 `no_conversation`、409 `reply_in_progress`(返事を作っている途中)。
    """
    conversation = _lock_open_conversation(db, resident)
    now = clock.utcnow()
    if is_generating(conversation, now):
        # 返事の保存より先に会話を終えると、返事が終わった会話に足されてしまう
        db.rollback()
        raise ApiError(409, errors.REPLY_IN_PROGRESS)
    farewell = ConversationMessage(
        conversation_id=conversation.id,
        seq=next_seq(db, conversation.id),
        role="ai",
        kind="farewell",
        content=FAREWELL,
        created_at=now,
    )
    db.add(farewell)
    conversation.last_activity_at = now
    conversation.ended_at = now
    conversation.end_reason = "resident"
    conversation.open_resident_id = None
    db.commit()
    return farewell


def begin_generation(db: Session, resident: Resident) -> Conversation:
    """返事を作る印を付ける。1台の端末が同時に送れる要求を1つにする(FR-019、C6)。

    印は条件付きの UPDATE で付け、更新件数で最初の1つだけを有効にする。別のタブや
    再読み込みから同時に送っても、同じ会話の行で止まる。

    Args:
        db: DB の Session。
        resident: 利用者。

    Returns:
        印を付けた会話。

    Raises:
        ApiError: 409 `no_conversation`、409 `reply_in_progress`。
    """
    conversation = get_open_conversation(db, resident)
    if conversation is None:
        raise ApiError(409, errors.NO_CONVERSATION)
    now = clock.utcnow()
    result = db.execute(
        update(Conversation)
        .where(
            Conversation.id == conversation.id,
            Conversation.open_resident_id.is_not(None),
            (Conversation.generating_since.is_(None))
            | (Conversation.generating_since < now - GENERATION_STALE_AFTER),
        )
        .values(generating_since=now)
    )
    db.commit()
    if result.rowcount == 0:
        raise ApiError(409, errors.REPLY_IN_PROGRESS)
    db.refresh(conversation)
    return conversation


def build_history(db: Session, conversation: Conversation) -> list[ChatTurn]:
    """推論に渡す履歴を、古い順に返す(FR-003、C7)。

    あいさつとお別れは決まった文なので含めない。

    Args:
        db: DB の Session。
        conversation: 会話。

    Returns:
        直近 `HISTORY_TURNS` 往復の発言。
    """
    rows = db.scalars(
        select(ConversationMessage)
        .where(
            ConversationMessage.conversation_id == conversation.id,
            ConversationMessage.kind == "message",
        )
        .order_by(ConversationMessage.seq.desc())
        .limit(HISTORY_TURNS * 2)
    ).all()
    return [
        ChatTurn(role="user" if row.role == "resident" else "assistant", content=row.content)
        for row in reversed(rows)
    ]


def to_conversation_out(db: Session, conversation: Conversation) -> ConversationOut:
    """利用者に見せる会話の形にする。

    Args:
        db: DB の Session。
        conversation: 会話。

    Returns:
        メッセージを順に並べた会話。
    """
    rows = db.scalars(
        select(ConversationMessage)
        .where(ConversationMessage.conversation_id == conversation.id)
        .order_by(ConversationMessage.seq)
    ).all()
    return ConversationOut(
        id=conversation.id,
        started_at=conversation.started_at,
        generating=is_generating(conversation, clock.utcnow()),
        messages=[to_message_out(row) for row in rows],
    )


def _group_resident(db: Session, group_id: str, resident_id: str) -> Resident:
    """グループの利用者を返す。

    Raises:
        ApiError: 404 `not_found`。他のグループの利用者も、存在しない利用者と同じにする
            (FR-029)。
    """
    resident = db.scalar(
        select(Resident).where(Resident.id == resident_id, Resident.group_id == group_id)
    )
    if resident is None:
        raise ApiError(404, errors.NOT_FOUND)
    return resident


def _end_idle_conversations(db: Session, resident: Resident) -> None:
    """利用者の終わっていない会話が無操作の時間を過ぎていれば終える。

    管理者が見る会話の終わり方を、利用者が次に開くまで「会話中」のままにしないため。
    """
    conversation = db.scalar(
        select(Conversation)
        .where(Conversation.open_resident_id == resident.id)
        .with_for_update()
    )
    if conversation is not None and end_if_idle(conversation):
        db.commit()
    else:
        db.rollback()


def list_conversations(db: Session, group_id: str, resident_id: str) -> ConversationListOut:
    """利用者の会話を新しい順に返す(FR-026)。

    Args:
        db: DB の Session。
        group_id: 管理者が所属するグループ。
        resident_id: 利用者。

    Returns:
        利用者と会話の概要の一覧。

    Raises:
        ApiError: 404 `not_found`。
    """
    resident = _group_resident(db, group_id, resident_id)
    _end_idle_conversations(db, resident)
    turns = (
        select(func.count())
        .where(
            ConversationMessage.conversation_id == Conversation.id,
            ConversationMessage.role == "resident",
            ConversationMessage.kind == "message",
        )
        .correlate(Conversation)
        .scalar_subquery()
    )
    rows = db.execute(
        select(Conversation, turns)
        .where(Conversation.resident_id == resident.id)
        # 同じ時刻に始まった会話でも順番が揺れないよう、id でも並べる
        .order_by(Conversation.started_at.desc(), Conversation.id.desc())
    ).all()
    return ConversationListOut(
        resident=ConversationResidentOut(id=resident.id, name=resident.name),
        conversations=[
            ConversationSummaryOut(
                id=c.id,
                started_at=c.started_at,
                ended_at=c.ended_at,
                end_reason=c.end_reason,
                turns=n,
            )
            for c, n in rows
        ],
    )


def get_conversation_detail(
    db: Session, group_id: str, resident_id: str, conversation_id: str
) -> ConversationDetailOut:
    """会話の全文を返す(FR-026)。

    Args:
        db: DB の Session。
        group_id: 管理者が所属するグループ。
        resident_id: 利用者。
        conversation_id: 会話。

    Returns:
        会話の全文。

    Raises:
        ApiError: 404 `not_found`。パスの利用者の会話でなければ、存在しない会話と同じにする。
    """
    resident = _group_resident(db, group_id, resident_id)
    _end_idle_conversations(db, resident)
    conversation = db.scalar(
        select(Conversation).where(
            Conversation.id == conversation_id, Conversation.resident_id == resident.id
        )
    )
    if conversation is None:
        raise ApiError(404, errors.NOT_FOUND)
    rows = db.scalars(
        select(ConversationMessage)
        .where(ConversationMessage.conversation_id == conversation.id)
        .order_by(ConversationMessage.seq)
    ).all()
    return ConversationDetailOut(
        id=conversation.id,
        resident=ConversationResidentOut(id=resident.id, name=resident.name),
        started_at=conversation.started_at,
        ended_at=conversation.ended_at,
        end_reason=conversation.end_reason,
        generating=is_generating(conversation, clock.utcnow()),
        messages=[to_message_out(row) for row in rows],
    )


def to_message_out(row: ConversationMessage) -> ChatMessageOut:
    """メッセージを応答の形にする。

    Args:
        row: メッセージ。

    Returns:
        応答のメッセージ。
    """
    return ChatMessageOut(
        role=row.role,
        kind=row.kind,
        content=row.content,
        interrupted=row.interrupted,
        created_at=row.created_at,
    )
