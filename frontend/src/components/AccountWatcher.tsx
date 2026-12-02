"use client";

import { useEffect } from "react";

import { listenAccountChanged } from "@/lib/account-channel";
import { api, ApiError } from "@/lib/api";
import { loginPath } from "@/lib/auth-path";
import type { Me } from "@/lib/types";

type Props = {
  /** この画面を表示している管理者の ID。 */
  adminId: string;
};

/**
 * 別のタブでのログアウトとアカウントの切り替えに気づき、この画面を切り替える。
 *
 * 気づく手段は2つある。別のタブからの知らせ(`BroadcastChannel`)と、このタブに
 * 戻ったときの確認である。後者は、知らせが届かない場合やログインの期限切れに備える。
 * どちらも `/api/auth/me` で今のログインを確かめてから判断する。
 */
export function AccountWatcher({ adminId }: Props) {
  useEffect(() => {
    let leaving = false;

    /**
     * 今のログインを確かめ直す。
     *
     * @param reason ログインが切れていたときに、ログイン画面に出す理由。別のタブからの
     *   知らせで確かめたなら `logged_out`、タブに戻ったときに確かめたなら `session_expired`。
     *   後者は7日の期限が切れただけのこともあり、「別のタブでログアウトされた」とは言えない。
     */
    async function verify(reason: "logged_out" | "session_expired") {
      if (leaving) {
        return;
      }
      let me: Me;
      try {
        me = await api<Me>("/api/auth/me", { redirectOnUnauthenticated: false });
      } catch (error) {
        if (error instanceof ApiError && error.status === 401) {
          leaving = true;
          // 表示済みのデータを残さないよう、操作を待たずにログイン画面へ移る
          window.location.replace(
            loginPath(window.location.pathname + window.location.search, reason),
          );
        }
        // 通信の一時的な失敗では何もしない。次の機会にもう一度確かめる
        return;
      }
      if (me.id !== adminId) {
        leaving = true;
        // 前のアカウントのグループは、新しいアカウントでは開けないことがあるのでトップへ戻す
        window.location.replace("/admin?notice=account_switched");
      }
    }

    function onVisible() {
      if (document.visibilityState === "visible") {
        void verify("session_expired");
      }
    }

    const stopListening = listenAccountChanged(() => void verify("logged_out"));
    document.addEventListener("visibilitychange", onVisible);
    window.addEventListener("focus", onVisible);
    return () => {
      stopListening();
      document.removeEventListener("visibilitychange", onVisible);
      window.removeEventListener("focus", onVisible);
    };
  }, [adminId]);

  return null;
}
