"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";

import { api, ApiError, isStaleView } from "@/lib/api";
import { adminMessage } from "@/lib/messages";

type Props = {
  /** 申請の API のパス。末尾に `/approve` か `/reject` を付けて呼ぶ。 */
  basePath: string;
  /** だれの申請か。ボタンを読み上げで区別できるようにする。 */
  subject: string;
};

/**
 * 申請の承認と却下のボタン。
 *
 * ほかの管理者が先に処理していた場合は、先に行われた処理が有効なので(FR-026)、
 * ボタンを消して、すでに処理されたことを伝える。このとき一覧は取得し直さない。
 * 取得し直すとこの行ごと消え、伝えるはずの文言も一緒に消えて、押した人には
 * 黙って行が消えたようにしか見えないためである。
 * 自分がグループから外されていた場合(404)や権限を失っていた場合(403)は、
 * 取得し直して、グループが見つからない画面や権限に合った表示にする。
 */
export function RequestActions({ basePath, subject }: Props) {
  const router = useRouter();
  const [submitting, setSubmitting] = useState(false);
  const [decidedElsewhere, setDecidedElsewhere] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function decide(action: "approve" | "reject") {
    setSubmitting(true);
    setError(null);
    try {
      await api(`${basePath}/${action}`, { method: "POST" });
      router.refresh();
    } catch (e) {
      const code = e instanceof ApiError ? e.code : "unknown_error";
      setError(adminMessage(code));
      if (code === "already_decided") {
        setDecidedElsewhere(true);
      } else if (isStaleView(e)) {
        router.refresh();
      }
      setSubmitting(false);
    }
  }

  return (
    <div className="admin-row">
      {!decidedElsewhere && (
        <>
          <button
            className="admin-button"
            type="button"
            disabled={submitting}
            onClick={() => decide("approve")}
            aria-label={`${subject}の申請を承認する`}
          >
            承認
          </button>
          <button
            className="admin-button danger"
            type="button"
            disabled={submitting}
            onClick={() => decide("reject")}
            aria-label={`${subject}の申請を却下する`}
          >
            却下
          </button>
        </>
      )}
      {error && (
        <span className="admin-error" role="alert">
          {error}
        </span>
      )}
    </div>
  );
}
