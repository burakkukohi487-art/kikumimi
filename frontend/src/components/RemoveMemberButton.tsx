"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";

import { api, ApiError, isStaleView } from "@/lib/api";
import { adminMessage } from "@/lib/messages";

type Props = {
  groupId: string;
  groupName: string;
  /** 外す管理者。`self` なら、自分がグループを抜ける。 */
  target: { kind: "self" } | { kind: "other"; adminId: string; label: string };
};

/**
 * 管理者をグループから外す、または自分でグループを抜けるボタン(FR-046)。
 *
 * 外すとグループの情報を見られなくなり、戻るには招待し直す必要があるので、確認を1回経る。
 * 最後のオーナーは API が拒否するので、その理由を表示する。
 */
export function RemoveMemberButton({ groupId, groupName, target }: Props) {
  const router = useRouter();
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const isSelf = target.kind === "self";

  async function onClick() {
    const question = isSelf
      ? `「${groupName}」を抜けますか?\n抜けると、このグループの情報を見られなくなります。戻るには、オーナーに招待し直してもらう必要があります。`
      : `${target.label}を「${groupName}」から外しますか?\n外された方は、このグループの情報を見られなくなります。`;
    if (!window.confirm(question)) {
      return;
    }
    setSubmitting(true);
    setError(null);
    const base = `/api/groups/${encodeURIComponent(groupId)}`;
    try {
      await api(
        isSelf ? `${base}/leave` : `${base}/members/${encodeURIComponent(target.adminId)}`,
        { method: isSelf ? "POST" : "DELETE" },
      );
      if (isSelf) {
        // もう所属していないので、グループの画面は開けない。トップへ戻る
        router.replace("/admin");
      }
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
        aria-label={isSelf ? "グループを抜ける" : `${target.label}をグループから外す`}
      >
        {isSelf ? "グループを抜ける" : "グループから外す"}
      </button>
      {error && (
        <span className="admin-error" role="alert">
          {error}
        </span>
      )}
    </div>
  );
}
