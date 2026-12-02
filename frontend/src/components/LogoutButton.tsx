"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";

import { notifyAccountChanged } from "@/lib/account-channel";
import { api } from "@/lib/api";

/** ログアウトして、ログイン画面へ移動するボタン。 */
export function LogoutButton() {
  const router = useRouter();
  const [submitting, setSubmitting] = useState(false);

  async function onClick() {
    setSubmitting(true);
    try {
      // ログインがすでに切れていても(401)、このあとログイン画面へ移るので、
      // api() の「期限切れ」のログイン画面への移動とは競わせない
      await api("/api/auth/logout", { method: "POST", redirectOnUnauthenticated: false });
    } catch {
      // ログアウトに失敗しても、ログイン画面へ移ればよい。もう一度ログインすれば元に戻る
    } finally {
      // 開いたままのほかのタブにも、ログアウトしたことを知らせる
      notifyAccountChanged();
      // すでにログインが切れていても、ログイン画面へ移ればよい
      router.replace("/admin/login");
      router.refresh();
    }
  }

  return (
    <button className="admin-button secondary" type="button" onClick={onClick} disabled={submitting}>
      ログアウト
    </button>
  );
}
