import Link from "next/link";

import { AdminHeader } from "@/components/AdminHeader";
import { adminGet, requireAdmin } from "@/lib/auth";
import type { Group } from "@/lib/types";

const ROLE_LABEL = { owner: "オーナー", member: "メンバー" } as const;

/** 管理画面のトップ。所属するグループの一覧を表示する。 */
export default async function AdminHome() {
  const me = await requireAdmin("/admin");
  const groups = await adminGet<Group[]>("/api/groups", "/admin");

  return (
    <main className="admin">
      <AdminHeader email={me.email} />
      <h1>グループ</h1>

      {groups.length === 0 ? (
        <section className="admin-card">
          <p>まだどのグループにも所属していません。</p>
          <p>
            新しくグループを作るか、オーナーから届いた管理者用の招待のリンク(または QR
            コード)を開いて、参加を申請してください。
          </p>
        </section>
      ) : (
        <ul className="admin-card">
          {groups.map((group) => (
            <li key={group.id}>
              <Link href={`/admin/groups/${group.id}`}>{group.name}</Link>{" "}
              <span className="admin-muted">({ROLE_LABEL[group.role]})</span>
            </li>
          ))}
        </ul>
      )}

      <p>
        <Link href="/admin/groups/new">グループを作成する</Link>
      </p>
    </main>
  );
}
