"""管理者による利用者の会話の閲覧(002 の US4、FR-026、FR-029)。"""

from fastapi import APIRouter

from app.deps import CurrentMembership, Db
from app.schemas import ConversationDetailOut, ConversationListOut
from app.services.conversations import get_conversation_detail, list_conversations

router = APIRouter(
    prefix="/api/groups/{group_id}/residents/{resident_id}/conversations",
    tags=["conversations"],
)


@router.get("")
def get_conversations(resident_id: str, member: CurrentMembership, db: Db) -> ConversationListOut:
    """利用者の会話を新しい順に返す。

    見守りは日々の業務なので、オーナーに限らずメンバーも見られる。
    """
    return list_conversations(db, member.group_id, resident_id)


@router.get("/{conversation_id}")
def get_conversation(
    resident_id: str, conversation_id: str, member: CurrentMembership, db: Db
) -> ConversationDetailOut:
    """会話の全文を返す。"""
    return get_conversation_detail(db, member.group_id, resident_id, conversation_id)
