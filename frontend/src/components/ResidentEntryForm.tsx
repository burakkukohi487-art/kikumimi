"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState, type FormEvent } from "react";

import { api, ApiError } from "@/lib/api";
import { useHydrated } from "@/lib/hydration";
import { residentMessage } from "@/lib/messages";

type Props = {
  /** 入口のトークン。 */
  token: string;
  /** 展示用のコード入りの入口(`?code=`)から開いたときの、入力済みにするコード。 */
  initialCode?: string;
};

type StartResult = { state: "registered" | "pending" };

/**
 * 利用開始の入力フォーム。入力欄はユーザー名とコードの2つだけにする(FR-022)。
 *
 * エラーになっても入力した値は消さない。高齢の利用者に、同じ入力をくり返させないためである。
 *
 * 同名の申請を却下された端末でも、送信の前に却下を確認済みにはしない。backend が、コードの
 * 照合を通って新しく登録や申請をするときに確認済みにする。先に確認済みにすると、コードの誤りで
 * 始められなかったときにも案内が消え、開き直しても戻らなくなるためである(FR-028)。
 */
export function ResidentEntryForm({ token, initialCode = "" }: Props) {
  const router = useRouter();
  const [name, setName] = useState("");
  // コード入りの入口でも、照合は手で入力した場合と同じにする(R17)。入力済みにするだけである
  const [code, setCode] = useState(initialCode);
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const hydrated = useHydrated();

  useEffect(() => {
    // アドレスバーや履歴にコードを残さない。画面を見せたり、URL を共有したりしたときに
    // コードが広まるのを防ぐためである(FR-042)
    if (new URLSearchParams(window.location.search).has("code")) {
      window.history.replaceState(null, "", window.location.pathname);
    }
  }, []);

  async function onSubmit(event: FormEvent) {
    event.preventDefault();
    // 二重に送信すると、2回目が「使用中の端末」として扱われてしまう
    if (submitting) {
      return;
    }
    // 空のまま送ると、コードの入力ミスとして数えられる。5回で全員が使えなくなるので、
    // 送る前に確かめる
    if (name.trim() === "") {
      setError(residentMessage("validation_error"));
      return;
    }
    const trimmedCode = code.trim();
    if (trimmedCode === "") {
      setError(residentMessage("invalid_code"));
      return;
    }

    setSubmitting(true);
    setError(null);
    try {
      const result = await api<StartResult>(`/api/entries/${encodeURIComponent(token)}/resident`, {
        body: { name, code: trimmedCode },
      });
      // 同名の人がいるときは、職員の確認を待つ画面へ進む
      router.replace(result.state === "registered" ? "/home" : "/pending");
      router.refresh();
    } catch (e) {
      const errorCode = e instanceof ApiError ? e.code : "unknown_error";
      if (errorCode === "device_busy") {
        // 別のタブなどで、すでに始めている。今の状態に合った画面へ振り分け直す
        router.replace("/");
        router.refresh();
        return;
      }
      // 入口がなくなっていた場合も、職員に確かめるよう案内する
      setError(residentMessage(errorCode === "not_found" ? "no_entry" : errorCode));
      setSubmitting(false);
    }
  }

  return (
    // 独自の文言で案内するので、ブラウザの小さな吹き出しの検証は使わない
    <form onSubmit={onSubmit} noValidate style={{ display: "contents" }}>
      <label>
        おなまえ
        <input
          className="resident-input"
          disabled={!hydrated}
          type="text"
          name="name"
          autoComplete="off"
          value={name}
          onChange={(e) => setName(e.target.value)}
        />
      </label>
      <label>
        コード
        <input
          className="resident-input"
          disabled={!hydrated}
          type="text"
          name="code"
          // 英数字のコードなので、先頭の大文字化や変換の候補で入力を乱さない
          autoComplete="off"
          autoCapitalize="none"
          autoCorrect="off"
          spellCheck={false}
          value={code}
          onChange={(e) => setCode(e.target.value)}
        />
      </label>
      {error && (
        <p className="resident-error" role="alert">
          {error}
        </p>
      )}
      <button className="resident-primary" type="submit" disabled={submitting || !hydrated}>
        はじめる
      </button>
    </form>
  );
}
