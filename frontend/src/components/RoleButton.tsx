"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";

import { api, ApiError, isStaleView } from "@/lib/api";
import { adminMessage } from "@/lib/messages";
import type { Role } from "@/lib/types";

type Props = {
  groupId: string;
  adminId: string;
  email: string;
  /** 今の役割。押すと反対の役割にする。 */
  role: Role;
};

/**
 * オーナー権限の付与と取り消しのボタン(FR-034)。
 *
 * 最後のオーナーの取り消しは API が拒否するので(FR-037)、その理由を表示する。
 */
export function RoleButton({ groupId, adminId, email, role }: Props) {
  const router = useRouter();
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const next: Role = role === "owner" ? "member" : "owner";

  async function onClick() {
    setSubmitting(true);
    setError(null);
    try {
      await api(
        `/api/groups/${encodeURIComponent(groupId)}/members/${encodeURIComponent(adminId)}/role`,
        { method: "PUT", body: { role: next } },
      );
      // 自分の権限を取り消した場合は、取得し直した画面が権限のない案内に変わる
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
        className={role === "owner" ? "admin-button danger" : "admin-button secondary"}
        type="button"
        disabled={submitting}
        onClick={onClick}
        aria-label={
          role === "owner"
            ? `${email}のオーナー権限を取り消す`
            : `${email}をオーナーにする`
        }
      >
        {role === "owner" ? "オーナー権限を取り消す" : "オーナーにする"}
      </button>
      {error && (
        <span className="admin-error" role="alert">
          {error}
        </span>
      )}
    </div>
  );
}
