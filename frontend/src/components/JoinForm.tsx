"use client";

import Link from "next/link";
import { useState, type FormEvent } from "react";

import { api, ApiError } from "@/lib/api";
import { useHydrated } from "@/lib/hydration";
import { adminMessage } from "@/lib/messages";

type Props = {
  /** 管理者用の入口のトークン。 */
  token: string;
};

type JoinResult = { group_name: string; status: "pending" | "already_member" };

/**
 * 管理者用の招待コードを入力して、グループへの参加を申請するフォーム。
 *
 * 結果には、API が返すグループ名と状態だけを使う。承認されるまで、グループの
 * ほかの情報は申請者に見せない(SC-011)。
 */
export function JoinForm({ token }: Props) {
  const [code, setCode] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const hydrated = useHydrated();
  const [result, setResult] = useState<JoinResult | null>(null);

  async function onSubmit(event: FormEvent) {
    event.preventDefault();
    // ブラウザの required は空白だけの値を通す。そのまま送ると空のコードとして入力ミスに
    // 数えられ、5回で管理者用のコードがほかの人にも使えなくなるので、送らずに案内する
    const trimmedCode = code.trim();
    if (trimmedCode === "") {
      setError(adminMessage("code_required"));
      return;
    }
    setSubmitting(true);
    setError(null);
    try {
      setResult(
        await api<JoinResult>(`/api/entries/${encodeURIComponent(token)}/join`, {
          body: { code: trimmedCode },
        }),
      );
    } catch (e) {
      setError(adminMessage(e instanceof ApiError ? e.code : "unknown_error"));
    } finally {
      setSubmitting(false);
    }
  }

  if (result) {
    return (
      <section className="admin-card" role="status">
        {result.status === "pending" ? (
          <p>
            「{result.group_name}」への参加を申請しました。オーナーが承認すると、グループを開けるようになります。
          </p>
        ) : (
          <p>すでに「{result.group_name}」に参加しています。</p>
        )}
        <p>
          <Link href="/admin">管理画面のトップへ</Link>
        </p>
      </section>
    );
  }

  return (
    <form className="admin-form" onSubmit={onSubmit}>
      <label>
        招待コード
        <input
          className="admin-input"
          disabled={!hydrated}
          required
          autoComplete="off"
          autoCapitalize="none"
          spellCheck={false}
          value={code}
          onChange={(e) => setCode(e.target.value)}
        />
      </label>
      {error && (
        <p className="admin-error" role="alert">
          {error}
        </p>
      )}
      <button className="admin-button" type="submit" disabled={submitting || !hydrated}>
        参加を申請する
      </button>
    </form>
  );
}
