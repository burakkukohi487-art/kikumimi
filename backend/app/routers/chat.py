"""利用者の AI との会話(specs/002-ai-chat/contracts/api.md)。"""

import json
from collections.abc import Iterator

from fastapi import APIRouter, Response
from fastapi.responses import StreamingResponse

from app import clock
from app.chat.generation import Event, start_generation
from app.chat.llm import ChatTurn
from app.chat.prompts import build_system_prompt
from app.deps import CurrentResident, Db
from app.schemas import ConversationEnvelope, ConversationOut, FarewellOut, MessageCreate
from app.services.conversations import (
    begin_generation,
    build_history,
    end_conversation,
    get_open_conversation,
    start_conversation,
    to_conversation_out,
    to_message_out,
)

router = APIRouter(prefix="/api/chat/conversation", tags=["chat"])


@router.get("")
def get_conversation(resident: CurrentResident, db: Db) -> ConversationEnvelope:
    """終わっていない会話を返す。なければ null(FR-025、FR-007)。

    終わった会話は返さない。利用者は自分の終わった会話を見返せない(FR-025)。
    """
    conversation = get_open_conversation(db, resident)
    if conversation is None:
        return ConversationEnvelope(conversation=None)
    return ConversationEnvelope(conversation=to_conversation_out(db, conversation))


@router.post("", status_code=201)
def post_conversation(resident: CurrentResident, response: Response, db: Db) -> ConversationOut:
    """会話を始める。終わっていない会話があれば、200 でそれを返す(FR-001、FR-007)。"""
    conversation, created = start_conversation(db, resident)
    if not created:
        response.status_code = 200
    return to_conversation_out(db, conversation)


@router.post("/messages")
def post_message(body: MessageCreate, resident: CurrentResident, db: Db) -> StreamingResponse:
    """メッセージを送り、返事を NDJSON のストリームで返す(FR-002、C3)。

    409 と 422 は、ストリームを始める前に通常の JSON のエラーで返す。ストリームを始めた後の
    エラーはイベントで返す。
    """
    received_at = clock.utcnow()
    conversation = begin_generation(db, resident)
    messages: list[ChatTurn] = [
        ChatTurn(role="system", content=build_system_prompt(resident.name)),
        *build_history(db, conversation),
        ChatTurn(role="user", content=body.content),
    ]
    events = start_generation(conversation.id, body.content, received_at, messages)

    def ndjson() -> Iterator[str]:
        first: Event = {"type": "accepted"}
        yield json.dumps(first, ensure_ascii=False) + "\n"
        for event in events:
            yield json.dumps(event, ensure_ascii=False) + "\n"

    return StreamingResponse(
        ndjson(),
        media_type="application/x-ndjson",
        headers={
            # 途中で溜め込まれず1行ずつ届くよう、キャッシュと圧縮とバッファーを止める(C3)
            "Cache-Control": "no-cache, no-transform",
            "X-Accel-Buffering": "no",
        },
    )


@router.post("/end")
def post_end(resident: CurrentResident, db: Db) -> FarewellOut:
    """「おわる」で会話を終える(FR-005)。"""
    return FarewellOut(farewell=to_message_out(end_conversation(db, resident)))
