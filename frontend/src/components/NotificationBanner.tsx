"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { api, isStaleView } from "@/lib/api";
import type { Notifications, Role } from "@/lib/types";

// 管理画面を開いたままでも、申請や無効化に気づけるようにする(R9)
const POLL_INTERVAL_MS = 30_000;

type Props = {
  groupId: string;
  role: Role;
  /** サーバーで取得した最初の値。表示のちらつきを防ぐ。 */
  initial: Notifications;
};

/**
 * グループの通知。未対応の要望、未処理の申請、入力ミスで無効になったコードを知らせる。
 *
 * 通知は API が毎回導出するので、処理や再発行が済めば次の取得で消える。
 */
export function NotificationBanner({ groupId, role, initial }: Props) {
  const router = useRouter();
  // 画面を取得し直したときは、親が key を変えて作り直すので、ここでは initial を追わない
  const [notifications, setNotifications] = useState(initial);

  useEffect(() => {
    const timer = setInterval(() => {
      api<Notifications>(`/api/groups/${encodeURIComponent(groupId)}/notifications`)
        .then(setNotifications)
        .catch((error: unknown) => {
          // グループから外された(404)ときは、古い通知とグループへのリンクを出し続けないよう、
          // 画面を取得し直して、グループが見つからない画面にする
          if (isStaleView(error)) {
            router.refresh();
          }
          // 一時的な失敗では表示を変えない。次の取得でもう一度試す
        });
    }, POLL_INTERVAL_MS);
    return () => clearInterval(timer);
  }, [groupId, router]);

  const base = `/admin/groups/${groupId}`;
  const { pending_join_requests, pending_name_requests, disabled_entries, open_wishes } =
    notifications;
  const items: React.ReactNode[] = [];

  // 利用者が待っている要望を、申請や入口の知らせより先に出す
  if (open_wishes > 0) {
    items.push(
      <li key="wishes">
        未対応のおねがいが {open_wishes} 件あります。
        <Link href={`${base}/wishes`}>おねがいを見る</Link>
      </li>,
    );
  }
  if (pending_name_requests > 0) {
    items.push(
      <li key="name">
        登録済みの名前での利用の申請が {pending_name_requests} 件あります。
        <Link href={`${base}/requests`}>申請を確認する</Link>
      </li>,
    );
  }
  if (pending_join_requests > 0) {
    items.push(
      <li key="join">
        管理者の参加申請が {pending_join_requests} 件あります。
        <Link href={`${base}/requests`}>申請を確認する</Link>
      </li>,
    );
  }
  if (disabled_entries.includes("resident")) {
    items.push(
      <li key="resident">
        利用者用のコードが、入力ミスが続いたため無効になりました。再発行するまで、新しい利用者は始められません。
        <Link href={`${base}/invites`}>コードを再発行する</Link>
      </li>,
    );
  }
  if (disabled_entries.includes("admin")) {
    items.push(
      <li key="admin">
        管理者用のコードが、入力ミスが続いたため無効になりました。
        {role === "owner" ? (
          <Link href={`${base}/invites`}>コードを再発行する</Link>
        ) : (
          // メンバーは管理者用のコードを扱えないので、オーナーへの連絡を案内する
          "オーナーに知らせてください。"
        )}
      </li>,
    );
  }

  if (items.length === 0) {
    return null;
  }
  return (
    <section className="admin-notice" role="status" aria-label="お知らせ">
      <ul className="admin-notice-list">{items}</ul>
    </section>
  );
}
