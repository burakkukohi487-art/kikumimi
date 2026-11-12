import { AdminHeader } from "@/components/AdminHeader";
import { GroupNav } from "@/components/GroupNav";
import { adminGet, requireAdmin } from "@/lib/auth";
import type { Entries, Group } from "@/lib/types";

/** 招待コードの画面。利用者用の入口とコードを表示する。 */
export default async function InvitesPage({ params }: PageProps<"/admin/groups/[id]/invites">) {
  const { id } = await params;
  const path = `/admin/groups/${id}/invites`;
  const me = await requireAdmin(path);
  const groupApi = `/api/groups/${encodeURIComponent(id)}`;
  const group = await adminGet<Group>(groupApi, path);
  const entries = await adminGet<Entries>(`${groupApi}/entries`, path);

  return (
    <main className="admin">
      <AdminHeader email={me.email} />
      <h1>{group.name}</h1>
      <GroupNav group={group} />

      <section className="admin-card" aria-labelledby="resident-entry">
        <h2 id="resident-entry">利用者用の入口</h2>
        <p className="admin-muted">
          利用者の端末でこのリンクを開き、ユーザー名とコードを入力すると利用を始められます。
        </p>
        <p>
          リンク: <span className="admin-url">{entries.resident.url}</span>
        </p>
        <p>
          コード: <span className="admin-code">{entries.resident.code ?? "(なし)"}</span>
        </p>
      </section>
    </main>
  );
}
