"use client";

import { useRouter } from "next/navigation";
import { type ReactNode, useState } from "react";

import { api, ApiError } from "@/lib/api";
import { residentMessage } from "@/lib/messages";

type Props = {
  /** 今の利用者のユーザー名。確認の文言に使う。 */
  name: string;
  /**
   * 確認していない間だけ出す、画面の主な操作(「おはなしする」など)。確認の間は
   * 「このまま使う」だけを主な操作にするため、隠す(plan.md の 1画面の主な操作は1つ)。
   */
  children?: ReactNode;
};

/**
 * 「利用者を切り替える」。確認を1回経てから、端末の登録を解除する(FR-021)。
 *
 * 押し間違えても登録が消えないよう、確認では「このまま使う」を主な操作にする。
 * 解除しても利用者の登録は残り、同じ入口の入力画面へ戻る。
 */
export function SwitchResident({ name, children }: Props) {
  const router = useRouter();
  const [confirming, setConfirming] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function onSwitch() {
    setSubmitting(true);
    setError(null);
    try {
      const { entry_token } = await api<{ entry_token: string }>("/api/device/switch", {
        method: "POST",
      });
      router.replace(`/e/${encodeURIComponent(entry_token)}`);
      router.refresh();
    } catch (e) {
      if (e instanceof ApiError && e.code === "device_not_found") {
        // 端末の有効期間が過ぎていた。すでに解除されているので、入口の案内へ進む
        router.replace("/");
        router.refresh();
        return;
      }
      setError(residentMessage("unknown_error"));
      setSubmitting(false);
    }
  }

  if (!confirming) {
    return (
      <>
        {children}
        <p>
          <button className="resident-secondary" type="button" onClick={() => setConfirming(true)}>
            利用者を切り替える
          </button>
        </p>
      </>
    );
  }

  return (
    <div className="resident-dialog" role="group" aria-label="利用者の切り替えの確認">
      <p>{name}さんの利用を終わって、ほかの方に切り替えますか?</p>
      {error && (
        <p className="resident-error" role="alert">
          {error}
        </p>
      )}
      <button
        className="resident-primary"
        type="button"
        onClick={() => setConfirming(false)}
        disabled={submitting}
      >
        このまま使う
      </button>
      <button className="resident-secondary" type="button" onClick={onSwitch} disabled={submitting}>
        切り替える
      </button>
    </div>
  );
}
