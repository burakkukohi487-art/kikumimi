import Link from "next/link";

import type { Group } from "@/lib/types";

/** グループの中の画面へのリンク。オーナーにだけ見せる画面は、役割で出し分ける。 */
export function GroupNav({ group }: { group: Group }) {
  const base = `/admin/groups/${group.id}`;
  return (
    <nav className="admin-nav" aria-label="グループのメニュー">
      <Link href={base}>利用者一覧</Link>
      <Link href={`${base}/invites`}>招待コード</Link>
      <Link href={`${base}/requests`}>申請</Link>
      {group.role === "owner" && <Link href={`${base}/members`}>メンバー</Link>}
    </nav>
  );
}
