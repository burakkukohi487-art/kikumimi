"use client";

import { useEffect, useState } from "react";

import { useHydrated } from "@/lib/hydration";

type Props = {
  /** コピーする文字列。 */
  value: string;
  /** 何をコピーするか。読み上げで、どのボタンかを区別するために使う。 */
  label: string;
};

type Status = "idle" | "copied" | "failed";

/**
 * Clipboard API が使えないときの代わり。
 *
 * Clipboard API は HTTPS か localhost でしか使えない。施設の LAN で IP アドレスの
 * http から開くと使えないので、古い方法でコピーする。
 */
function copyWithTextarea(value: string): boolean {
  const textarea = document.createElement("textarea");
  textarea.value = value;
  // 画面に出さず、スクロールも動かさないよう、固定位置で見えなくする
  textarea.setAttribute("readonly", "");
  textarea.style.position = "fixed";
  textarea.style.opacity = "0";
  document.body.appendChild(textarea);
  textarea.select();
  try {
    return document.execCommand("copy");
  } catch {
    return false;
  } finally {
    textarea.remove();
  }
}

/**
 * 文字列をクリップボードにコピーするボタン。
 *
 * 入口のリンクは長く、手で選ぶと端が欠けやすい。コードも前後の空白まで選びやすいので、
 * ボタン1つで、余分なものなくコピーできるようにする。
 * コピーできたかは見た目ではわかりにくいので、結果を文で知らせ、読み上げにも伝える。
 */
export function CopyButton({ value, label }: Props) {
  const hydrated = useHydrated();
  const [status, setStatus] = useState<Status>("idle");

  // 知らせたままだと、次に押したときに変化がわからないので、少しして消す
  useEffect(() => {
    if (status === "idle") {
      return;
    }
    const timer = window.setTimeout(() => setStatus("idle"), 3000);
    return () => window.clearTimeout(timer);
  }, [status]);

  async function onClick() {
    let copied = false;
    if (navigator.clipboard && window.isSecureContext) {
      try {
        await navigator.clipboard.writeText(value);
        copied = true;
      } catch {
        copied = copyWithTextarea(value);
      }
    } else {
      copied = copyWithTextarea(value);
    }
    setStatus(copied ? "copied" : "failed");
  }

  return (
    <span className="admin-row">
      <button
        className="admin-button secondary"
        type="button"
        disabled={!hydrated}
        onClick={onClick}
        aria-label={`${label}をコピー`}
      >
        コピー
      </button>
      <span
        className={status === "failed" ? "admin-error" : "admin-muted"}
        role="status"
      >
        {status === "copied" && "コピーしました"}
        {status === "failed" && "コピーできませんでした。文字を選んでコピーしてください"}
      </span>
    </span>
  );
}
