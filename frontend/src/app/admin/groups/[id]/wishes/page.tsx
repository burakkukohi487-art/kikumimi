import { AdminHeader } from "@/components/AdminHeader";
import { GroupNav } from "@/components/GroupNav";
import { GroupSwitcher } from "@/components/GroupSwitcher";
import { WishList } from "@/components/WishList";
import { adminGet, requireAdmin } from "@/lib/auth";
import type { Group, Page, WishItem } from "@/lib/types";

/**
 * 利用者からの要望の画面(005 US2。FR-012)。
 *
 * 未対応の要望を、待たせている順に対応できるよう古い順に表示する。所属していない
 * グループは、API が 404 を返すので 404 の画面になる(FR-024)。
 */
export default async function WishesPage({ params }: PageProps<"/admin/groups/[id]/wishes">) {
  const { id } = await params;
  const path = `/admin/groups/${id}/wishes`;
  const me = await requireAdmin(path);
  const groupApi = `/api/groups/${encodeURIComponent(id)}`;
  const group = await adminGet<Group>(groupApi, path);
  const [open, groups] = await Promise.all([
    adminGet<Page<WishItem>>(`${groupApi}/wishes?status=open`, path),
    adminGet<Group[]>("/api/groups", path),
  ]);

  return (
    <main className="admin">
      <AdminHeader me={me} />
      <GroupSwitcher groups={groups} currentId={group.id} />
      <h1>{group.name}</h1>
      <GroupNav group={group} />

      <section className="admin-card" aria-labelledby="open-wishes">
        <h2 id="open-wishes">未対応のおねがい</h2>
        <WishList
          // サーバーで取得し直したら、読み込んだ続きを捨てて最初の50件から作り直す
          key={JSON.stringify(open.items.map((item) => item.id))}
          groupId={group.id}
          status="open"
          initial={open}
        />
      </section>
    </main>
  );
}
