"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";

import { api, ApiError } from "@/lib/api";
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
 * ほかの管理者が先に処理していた場合は、その旨を伝えて一覧を取得し直す。
 * 先に行われた処理が有効だからである(FR-026)。結果にかかわらず取得し直すので、
 * 自分がグループから外されていた場合(404 `not_found`)も、グループが見つからない画面になる。
 */
export function RequestActions({ basePath, subject }: Props) {
  const router = useRouter();
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function decide(action: "approve" | "reject") {
    setSubmitting(true);
    setError(null);
    try {
      await api(`${basePath}/${action}`, { method: "POST" });
    } catch (e) {
      setError(adminMessage(e instanceof ApiError ? e.code : "unknown_error"));
    } finally {
      setSubmitting(false);
      router.refresh();
    }
  }

  return (
    <div className="admin-row">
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
      {error && (
        <span className="admin-error" role="alert">
          {error}
        </span>
      )}
    </div>
  );
}
