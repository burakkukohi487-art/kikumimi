"use client";

import { useId, useRef } from "react";

import { clampText, textLength } from "@/lib/text";

type Props = {
  /** 欄の見出し。 */
  label: string;
  value: string;
  onChange: (value: string) => void;
  /** 上限の文字数(自由記入は200、要望の短い文は100)。 */
  max: number;
  /** 欄の下に出す補足(「書かなくてもおくれます」など)。 */
  hint?: string;
};

/**
 * 利用者向けの、残りの文字数を出す文の入力欄(research R9)。
 *
 * `maxLength` 属性は UTF-16 の単位で数え、絵文字などを2文字に数えるので使わず、backend と
 * 同じ数え方(`textLength`)で上限を守る。日本語の変換中に切り詰めると変換が壊れるので、
 * 変換中は切らず、確定したときに上限まで切る。
 */
export function CountedTextarea({ label, value, onChange, max, hint }: Props) {
  const id = useId();
  const composing = useRef(false);
  const remaining = max - textLength(value);

  return (
    <label htmlFor={id}>
      {label}
      <textarea
        id={id}
        className="resident-input resident-textarea"
        value={value}
        rows={4}
        onChange={(event) => {
          const next = event.target.value;
          onChange(composing.current ? next : clampText(next, max));
        }}
        onCompositionStart={() => {
          composing.current = true;
        }}
        onCompositionEnd={(event) => {
          composing.current = false;
          onChange(clampText(event.currentTarget.value, max));
        }}
        aria-describedby={`${id}-count`}
      />
      <span id={`${id}-count`} className="resident-count" aria-live="polite">
        {hint ? `${hint} ` : ""}あと {Math.max(remaining, 0)} 文字
      </span>
    </label>
  );
}
