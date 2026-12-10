"use client";

import { useEffect, useRef } from "react";

import { chatMessages } from "@/lib/messages";

/** 画面に出す1つの吹き出し。 */
export type Bubble = {
  /** React の key。保存前のメッセージにも付けるため、画面で振る。 */
  key: string;
  role: "resident" | "ai";
  content: string;
  interrupted?: boolean;
};

type Props = {
  bubbles: Bubble[];
  /**
   * 作っている途中の返事。null なら返事を待っていない。空文字なら、返事が届き始める前で、
   * 「…」を出す。
   */
  reply: string | null;
};

/**
 * 会話のメッセージの一覧。AI は左、利用者は右に寄せる(contracts/screens.md)。
 *
 * 新しいメッセージや返事の続きが届いたら、一番下まで送る。
 */
export function MessageList({ bubbles, reply }: Props) {
  const bottom = useRef<HTMLDivElement>(null);

  useEffect(() => {
    bottom.current?.scrollIntoView({ block: "end" });
  }, [bubbles, reply]);

  return (
    // 読み上げソフトに、届いた返事を読ませる
    <div className="chat-messages" role="log" aria-live="polite">
      {bubbles.map((bubble) => (
        <p key={bubble.key} className={`chat-bubble ${bubble.role}`}>
          {bubble.content}
          {bubble.interrupted && (
            <span className="chat-bubble-note">{chatMessages.interrupted_mark}</span>
          )}
        </p>
      ))}
      {reply !== null && (
        <p className="chat-bubble ai" aria-busy={reply === ""}>
          {reply === "" ? <span aria-label={chatMessages.thinking_label}>…</span> : reply}
        </p>
      )}
      <div ref={bottom} />
    </div>
  );
}
