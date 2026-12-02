import Link from "next/link";

import type { Me } from "@/lib/types";

import { AccountWatcher } from "./AccountWatcher";
import { LogoutButton } from "./LogoutButton";

/**
 * 管理画面の上部。ログイン中の管理者とログアウトを置く。
 *
 * ログイン中の画面には必ず置くので、別のタブでのログアウトや切り替えの見張りもここに置く。
 */
export function AdminHeader({ me }: { me: Me }) {
  return (
    <header className="admin-header">
      <AccountWatcher adminId={me.id} />
      <Link href="/admin">kikumimi 管理画面</Link>
      <div className="admin-row">
        {/* 名前は重複しうるので、どのアカウントかが分かるようメールアドレスも添える */}
        <span>
          {me.name} <span className="admin-muted">({me.email})</span>
        </span>
        <LogoutButton />
      </div>
    </header>
  );
}
