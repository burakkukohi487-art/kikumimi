"use client";

import { type FormEvent, useLayoutEffect, useRef } from "react";

/** 1回のメッセージの上限(FR-004)。backend の検証と同じ数え方にする。 */
export const MAX_MESSAGE_LENGTH = 200;

/** 残りの文字数を出し始める残り(contracts/screens.md)。 */
const SHOW_REMAINING_FROM = 20;

/**
 * 文字数を、backend と同じく文字(コードポイント)で数える。
 *
 * `String.length` は UTF-16 の単位で数えるので、絵文字などを2文字に数えてしまう。
 */
export function countChars(value: string): number {
  return Array.from(value.normalize("NFC")).length;
}

type Props = {
  value: string;
  onChange: (value: string) => void;
  onSend: () => void;
  /** 返事を待っている間など、送れないとき true。 */
  disabled: boolean;
};

/**
 * メッセージの入力欄と「おくる」ボタン。会話の画面の主な操作(plan.md)。
 *
 * Enter では送らない。日本語の変換の確定で Enter を押したときに、書きかけで送らないため。
 */
export function ChatInput({ value, onChange, onSend, disabled }: Props) {
  const remaining = MAX_MESSAGE_LENGTH - countChars(value);
  const empty = value.trim() === "";
  const textarea = useRef<HTMLTextAreaElement>(null);

  // 最初は1行の高さにし、書いた分だけ縦に伸ばす。メッセージの一覧を広く見せるため。
  // CSS の field-sizing は iOS の Safari が対応していないので、高さを測って合わせる
  useLayoutEffect(() => {
    const element = textarea.current;
    if (!element) {
      return;
    }
    element.style.height = "auto";
    // scrollHeight は枠線を含まないので、枠線の分を足す(box-sizing: border-box のため)
    const border = element.offsetHeight - element.clientHeight;
    element.style.height = `${element.scrollHeight + border}px`;
  }, [value]);

  function onInput(next: string) {
    const chars = Array.from(next.normalize("NFC"));
    // 上限を超える分は入力させない(spec のエッジケース)。貼り付けでも同じにする
    onChange(chars.length > MAX_MESSAGE_LENGTH ? chars.slice(0, MAX_MESSAGE_LENGTH).join("") : next);
  }

  function onSubmit(event: FormEvent) {
    event.preventDefault();
    if (!disabled && !empty) {
      onSend();
    }
  }

  return (
    <form className="chat-form" onSubmit={onSubmit}>
      <label>
        <span className="chat-visually-hidden">お話しすること</span>
        <textarea
          ref={textarea}
          className="resident-input chat-textarea"
          value={value}
          onChange={(event) => onInput(event.target.value)}
          rows={1}
          placeholder="ここに書いてください"
        />
      </label>
      {remaining <= SHOW_REMAINING_FROM && <p className="chat-remaining">あと{remaining}文字</p>}
      <button className="resident-primary" type="submit" disabled={disabled || empty}>
        おくる
      </button>
    </form>
  );
}
