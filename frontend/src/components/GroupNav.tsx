import Link from "next/link";

import type { Group } from "@/lib/types";

/**
 * グループの中の画面へのリンク。
 *
 * どの画面も所属する全員が開ける。オーナーにだけ許す操作は、各画面の中で出し分ける。
 */
export function GroupNav({ group }: { group: Group }) {
  const base = `/admin/groups/${group.id}`;
  return (
    <nav className="admin-nav" aria-label="グループのメニュー">
      <Link href={base}>利用者一覧</Link>
      <Link href={`${base}/wishes`}>おねがい</Link>
      <Link href={`${base}/invites`}>招待コード</Link>
      <Link href={`${base}/requests`}>申請</Link>
      <Link href={`${base}/members`}>メンバー</Link>
    </nav>
  );
}
