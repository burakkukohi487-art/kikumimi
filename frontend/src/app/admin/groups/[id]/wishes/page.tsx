import { AdminHeader } from "@/components/AdminHeader";
import { GroupNav } from "@/components/GroupNav";
import { GroupSwitcher } from "@/components/GroupSwitcher";
import { WishList } from "@/components/WishList";
import { adminGet, requireAdmin } from "@/lib/auth";
import type { Group, Page, WishItem } from "@/lib/types";

/**
 * 利用者からの要望の画面(005 US2、US3。FR-009〜012)。
 *
 * 未対応の要望は、待たせている順に対応できるよう古い順に、対応済みの要望は、最近の
 * 対応を確かめやすいよう対応した日時の新しい順に、分けて表示する。所属していない
 * グループは、API が 404 を返すので 404 の画面になる(FR-024)。
 */
export default async function WishesPage({ params }: PageProps<"/admin/groups/[id]/wishes">) {
  const { id } = await params;
  const path = `/admin/groups/${id}/wishes`;
  const me = await requireAdmin(path);
  const groupApi = `/api/groups/${encodeURIComponent(id)}`;
  const group = await adminGet<Group>(groupApi, path);
  const [open, done, groups] = await Promise.all([
    adminGet<Page<WishItem>>(`${groupApi}/wishes?status=open`, path),
    adminGet<Page<WishItem>>(`${groupApi}/wishes?status=done`, path),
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
        <WishList groupId={group.id} status="open" initial={open} />
      </section>

      <section className="admin-card" aria-labelledby="done-wishes">
        <h2 id="done-wishes">対応済みのおねがい</h2>
        <p className="admin-muted">
          押し間違えたときは「未対応に戻す」で戻せます。利用者の画面の表示も「職員さんに届いています」に戻ります。
        </p>
        <WishList groupId={group.id} status="done" initial={done} />
      </section>
    </main>
  );
}
