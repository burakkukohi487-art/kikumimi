"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { api } from "@/lib/api";
import { residentMessage } from "@/lib/messages";
import type { DeviceState } from "@/lib/types";

// 職員が承認または却下したら、利用者が何もしなくても画面が進むようにする(R9)
const POLL_INTERVAL_MS = 5_000;

/**
 * 確認待ちの間、端末の状態を見張り、変わったら画面を進める。取り下げのボタンも置く。
 *
 * 進む先は、サーバー側の画面が端末の状態から決める。ここでは取得し直すだけである。
 */
export function PendingWatcher() {
  const router = useRouter();
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const timer = setInterval(() => {
      api<DeviceState>("/api/device")
        .then((device) => {
          if (device.state !== "pending") {
            router.refresh();
          }
        })
        // 一時的な失敗では待ち続ける。次の取得でもう一度試す
        .catch(() => {});
    }, POLL_INTERVAL_MS);
    return () => clearInterval(timer);
  }, [router]);

  async function onWithdraw() {
    setSubmitting(true);
    setError(null);
    try {
      await api("/api/device/withdraw", { method: "POST" });
      // 同時に承認されていた場合は承認が有効なので、行き先は端末の状態に任せる
      router.refresh();
    } catch {
      setError(residentMessage("unknown_error"));
      setSubmitting(false);
    }
  }

  return (
    <>
      {error && (
        <p className="resident-error" role="alert">
          {error}
        </p>
      )}
      <p>
        <button
          className="resident-secondary"
          type="button"
          onClick={onWithdraw}
          disabled={submitting}
        >
          ちがう名前で入れなおす
        </button>
      </p>
    </>
  );
}
