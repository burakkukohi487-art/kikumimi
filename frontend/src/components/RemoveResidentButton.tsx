"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";

import { api, ApiError, isStaleView } from "@/lib/api";
import { adminMessage } from "@/lib/messages";

type Props = {
  groupId: string;
  residentId: string;
  name: string;
};

/**
 * 利用者の登録を解除するボタン(FR-047)。
 *
 * 解除すると利用者の記録は消えて元に戻せず、使っていた端末も入力画面に戻るので、
 * 確認を1回経る。展示の後に来場者の情報を片付けるのにも使う。
 */
export function RemoveResidentButton({ groupId, residentId, name }: Props) {
  const router = useRouter();
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function onClick() {
    if (
      !window.confirm(
        `${name}さんの登録を解除しますか?\n` +
          "解除すると元に戻せません。使っていた端末は、次に開いたときに名前とコードの入力画面になります。",
      )
    ) {
      return;
    }
    setSubmitting(true);
    setError(null);
    try {
      await api(
        `/api/groups/${encodeURIComponent(groupId)}/residents/${encodeURIComponent(residentId)}`,
        { method: "DELETE" },
      );
      router.refresh();
    } catch (e) {
      setError(adminMessage(e instanceof ApiError ? e.code : "unknown_error"));
      setSubmitting(false);
      if (isStaleView(e)) {
        router.refresh();
      }
    }
  }

  return (
    <div className="admin-row">
      <button
        className="admin-button danger"
        type="button"
        disabled={submitting}
        onClick={onClick}
        aria-label={`${name}さんの登録を解除する`}
      >
        登録を解除
      </button>
      {error && (
        <span className="admin-error" role="alert">
          {error}
        </span>
      )}
    </div>
  );
}
