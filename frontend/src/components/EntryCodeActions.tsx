"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";

import { api, ApiError, isStaleView } from "@/lib/api";
import { adminMessage } from "@/lib/messages";

type Props = {
  groupId: string;
  kind: "resident" | "admin";
  /** 今、コードがあるか。発行のボタンの文言と、無効化のボタンの有無を決める。 */
  hasCode: boolean;
};

// 再発行や無効化の後、印刷した古い QR を使うと入力ミスに数えられ、新しいコードまで
// 無効になりうる(R17)。操作の前に必ず知らせる(FR-042)
const PREFILLED_WARNING =
  "これまでの「展示用(コード入り)」の QR コードとリンクは使えなくなります。\n" +
  "印刷したものは、作り直してください。古いものを使うと入力ミスとして数えられます。\n\n" +
  "続けますか?";

/** コードの発行と無効化のボタン。操作の後は画面を取得し直す。 */
export function EntryCodeActions({ groupId, kind, hasCode }: Props) {
  const router = useRouter();
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function run(action: "issue" | "disable") {
    // 利用者用のコードを変えるときだけ確かめる。コード入りの入口があるのは利用者用だけである
    if (kind === "resident" && hasCode && !window.confirm(PREFILLED_WARNING)) {
      return;
    }
    setSubmitting(true);
    setError(null);
    try {
      await api(`/api/groups/${encodeURIComponent(groupId)}/entries/${kind}/${action}`, {
        method: "POST",
      });
      router.refresh();
    } catch (e) {
      setError(adminMessage(e instanceof ApiError ? e.code : "unknown_error"));
      if (isStaleView(e)) {
        router.refresh();
      }
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="admin-row">
      <button
        className="admin-button"
        type="button"
        disabled={submitting}
        onClick={() => run("issue")}
      >
        {hasCode ? "コードを再発行する" : "コードを発行する"}
      </button>
      {hasCode && (
        <button
          className="admin-button danger"
          type="button"
          disabled={submitting}
          onClick={() => run("disable")}
        >
          コードを無効にする
        </button>
      )}
      {error && (
        <p className="admin-error" role="alert">
          {error}
        </p>
      )}
    </div>
  );
}
