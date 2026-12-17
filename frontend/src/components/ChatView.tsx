"use client";

import { useRouter } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";

import { ChatInput } from "@/components/ChatInput";
import { type Bubble, MessageList } from "@/components/MessageList";
import { api, ApiError } from "@/lib/api";
import { sendMessage } from "@/lib/chat-stream";
import { chatMessages } from "@/lib/messages";
import type { ChatMessage, Conversation } from "@/lib/types";

/** 再読み込みした画面が、作っている途中の返事の保存を待って取り直す間隔(C4)。 */
const POLL_INTERVAL_MS = 2000;

type Props = {
  /** 画面を開いた時点の終わっていない会話。なければ null で、開いた時点で始める。 */
  initial: Conversation | null;
};

let bubbleCount = 0;

/** 画面の中だけで使う吹き出しの key を振る。 */
function nextKey(): string {
  bubbleCount += 1;
  return `b${bubbleCount}`;
}

function toBubbles(messages: ChatMessage[]): Bubble[] {
  return messages.map((message) => ({
    key: nextKey(),
    role: message.role,
    content: message.content,
    interrupted: message.interrupted,
  }));
}

/**
 * AI との会話の画面(specs/002-ai-chat/contracts/screens.md の `/chat`)。
 *
 * 返事は届いた部分から少しずつ表示する(FR-002)。返事を待っている間は、送信も「おわる」も
 * できない(FR-019)。返事を作れなかったときは、送った文を入力欄に戻して送り直せるようにする
 * (FR-022)。
 */
export function ChatView({ initial }: Props) {
  const router = useRouter();
  const [bubbles, setBubbles] = useState<Bubble[]>(() => toBubbles(initial?.messages ?? []));
  // 再読み込みの前に送った返事を作っている途中なら、開いた時点から返事を待つ表示にする
  const [reply, setReply] = useState<string | null>(initial?.generating ? "" : null);
  // 会話を始める前に送ると、会話がないと断られ、始め直しの案内が出てしまう。
  // 会話を始め終わるまでは送れないようにする
  const [busy, setBusy] = useState(initial === null || initial.generating);
  const [ending, setEnding] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [input, setInput] = useState("");
  const pollTimer = useRef<ReturnType<typeof setTimeout> | null>(null);

  /** 端末の登録が外れた。001 の端末の状態で振り分け直す。 */
  const leave = useCallback(() => {
    router.replace("/");
    router.refresh();
  }, [router]);

  const handleUnexpected = useCallback(
    (error: unknown): boolean => {
      if (error instanceof ApiError && error.status === 401) {
        leave();
        return true;
      }
      return false;
    },
    [leave],
  );

  const show = useCallback((conversation: Conversation) => {
    setBubbles(toBubbles(conversation.messages));
  }, []);

  const start = useCallback(async () => {
    try {
      const conversation = await api<Conversation>("/api/chat/conversation", { method: "POST" });
      show(conversation);
    } catch (error) {
      if (!handleUnexpected(error)) {
        setNotice(chatMessages.unknown_error);
      }
    } finally {
      // 始められなくても送れるようにする。送れば会話がないと断られ、始め直せる
      setBusy(false);
    }
  }, [show, handleUnexpected]);

  /**
   * 作っている途中の返事が保存されるまで、会話を取り直す。再読み込みした画面や、
   * 別のタブで送った返事を待つときに使う(C4)。待っている表示は呼び出し側で出す。
   */
  const schedulePoll = useCallback(() => {
    const poll = async () => {
      try {
        const { conversation } = await api<{ conversation: Conversation | null }>(
          "/api/chat/conversation",
        );
        if (conversation === null) {
          setReply(null);
          setBusy(false);
          await start();
          return;
        }
        if (conversation.generating) {
          pollTimer.current = setTimeout(poll, POLL_INTERVAL_MS);
          return;
        }
        show(conversation);
        setReply(null);
        setBusy(false);
        setNotice(null);
      } catch (error) {
        if (!handleUnexpected(error)) {
          pollTimer.current = setTimeout(poll, POLL_INTERVAL_MS);
        }
      }
    };
    pollTimer.current = setTimeout(poll, POLL_INTERVAL_MS);
  }, [show, start, handleUnexpected]);

  useEffect(() => {
    if (initial === null) {
      // 終わっていない会話がなければ、開いた時点で始める
      const timer = setTimeout(() => void start(), 0);
      return () => clearTimeout(timer);
    }
    if (initial.generating) {
      schedulePoll();
    }
    return () => {
      if (pollTimer.current) {
        clearTimeout(pollTimer.current);
      }
    };
    // 開いたときに一度だけ行う
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  async function onSend() {
    const text = input.normalize("NFC").trim();
    if (!text || busy || ending) {
      return;
    }
    const sentKey = nextKey();
    // 送ったメッセージを、返事を待たずに一覧に出す
    setBubbles((current) => [...current, { key: sentKey, role: "resident", content: text }]);
    setInput("");
    setNotice(null);
    setBusy(true);
    setReply("");

    /** 送ったメッセージを一覧から消し、入力欄に戻す(FR-022)。 */
    const giveBack = (message: string | null) => {
      setBubbles((current) => current.filter((bubble) => bubble.key !== sentKey));
      setInput(text);
      setNotice(message);
    };

    let received = "";
    let finished = false;
    let waiting = false;
    try {
      for await (const event of sendMessage(text)) {
        if (event.type === "waiting") {
          setNotice(chatMessages.waiting);
        } else if (event.type === "delta") {
          received += event.text;
          setReply(received);
          setNotice(null);
        } else if (event.type === "done") {
          finished = true;
          setBubbles((current) => [
            ...current,
            { key: nextKey(), role: "ai", content: received.trim() },
          ]);
        } else if (event.type === "error") {
          finished = true;
          if (event.code === "conversation_gone") {
            leave();
          } else if (event.partial) {
            setBubbles((current) => [
              ...current,
              { key: nextKey(), role: "ai", content: received.trim(), interrupted: true },
            ]);
            setNotice(chatMessages.interrupted);
          } else {
            giveBack(chatMessages.unavailable);
          }
        }
      }
      if (!finished) {
        throw new Error("返事の途中で通信が終わりました");
      }
    } catch (error) {
      if (error instanceof ApiError) {
        if (handleUnexpected(error)) {
          return;
        }
        if (error.code === "no_conversation") {
          // 無操作の10分で会話が終わっていた。新しく始め、書いた文は入力欄に残す
          giveBack(chatMessages.restarted);
          await start();
        } else if (error.code === "reply_in_progress") {
          // 別のタブや再読み込みの前に送った返事を作っている途中。保存されるまで待つ
          giveBack(chatMessages.reply_in_progress);
          waiting = true;
          setReply("");
          schedulePoll();
        } else {
          giveBack(chatMessages.unavailable);
        }
      } else if (received.trim()) {
        // 返事の途中で通信が切れた。そこまでの返事を残す(spec のエッジケース)
        setBubbles((current) => [
          ...current,
          { key: nextKey(), role: "ai", content: received.trim(), interrupted: true },
        ]);
        setNotice(chatMessages.interrupted);
      } else {
        giveBack(chatMessages.unavailable);
      }
    } finally {
      if (!waiting) {
        setReply(null);
        setBusy(false);
      }
    }
  }

  async function onEnd() {
    setEnding(true);
    setNotice(null);
    try {
      // お別れは会話の記録に残るが、画面には出さずにすぐ戻る。お別れを見せてから少し
      // 待って戻ると、押した操作と画面の移動が結びつかず分かりにくいため
      await api("/api/chat/conversation/end", { method: "POST" });
      router.push("/home");
      router.refresh();
    } catch (error) {
      if (handleUnexpected(error)) {
        return;
      }
      if (error instanceof ApiError && error.code === "no_conversation") {
        // すでに終わっていた。利用者画面へ戻るだけでよい
        router.push("/home");
        router.refresh();
        return;
      }
      setNotice(
        error instanceof ApiError && error.code === "reply_in_progress"
          ? chatMessages.reply_in_progress
          : chatMessages.unknown_error,
      );
      setEnding(false);
    }
  }

  return (
    <>
      <div className="chat-info">
        <p>{chatMessages.reference}</p>
        <p>{chatMessages.visible_to_staff}</p>
      </div>
      <MessageList bubbles={bubbles} reply={reply} />
      {notice && (
        <p className="resident-notice" role="status">
          {notice}
        </p>
      )}
      <ChatInput value={input} onChange={setInput} onSend={onSend} disabled={busy || ending} />
      <p>
        <button
          className="resident-secondary"
          type="button"
          onClick={onEnd}
          disabled={busy || ending}
        >
          おわる
        </button>
      </p>
    </>
  );
}
