import Link from "next/link";

import { LogoutButton } from "./LogoutButton";

/** 管理画面の上部。ログイン中のメールアドレスとログアウトを置く。 */
export function AdminHeader({ email }: { email: string }) {
  return (
    <header className="admin-header">
      <Link href="/admin">kikumimi 管理画面</Link>
      <div className="admin-row">
        <span className="admin-muted">{email}</span>
        <LogoutButton />
      </div>
    </header>
  );
}
