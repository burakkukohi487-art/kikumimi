/**
 * AI へのメッセージの送信と、返事のストリームの読み取り(specs/002-ai-chat の C3)。
 *
 * 返事は NDJSON(1行に1つの JSON)で少しずつ届く。本文を送る POST なので、GET しか
 * 使えない EventSource ではなく、fetch の ReadableStream で読む。
 */

import { toApiError } from "./api";
import type { ChatEvent } from "./types";

/**
 * メッセージを送り、返事のイベントを届いた順に返す。
 *
 * 1行が複数のかたまりに分かれて届いても、改行までためてから読む。
 *
 * @param content 送るメッセージ。
 * @throws {ApiError} ストリームを始める前のエラー(409 `no_conversation`、
 *   409 `reply_in_progress`、422 `validation_error`、401 `device_not_found`)。
 * @throws {Error} 通信が途中で切れた場合。
 */
export async function* sendMessage(content: string): AsyncGenerator<ChatEvent> {
  const response = await fetch("/api/chat/conversation/messages", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ content }),
    cache: "no-store",
  });
  if (!response.ok) {
    throw await toApiError(response);
  }
  if (!response.body) {
    throw new Error("応答に本文がありません");
  }
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) {
      break;
    }
    buffer += value;
    let newline = buffer.indexOf("\n");
    while (newline >= 0) {
      const line = buffer.slice(0, newline).trim();
      buffer = buffer.slice(newline + 1);
      if (line) {
        yield JSON.parse(line) as ChatEvent;
      }
      newline = buffer.indexOf("\n");
    }
  }
  if (buffer.trim()) {
    yield JSON.parse(buffer) as ChatEvent;
  }
}
