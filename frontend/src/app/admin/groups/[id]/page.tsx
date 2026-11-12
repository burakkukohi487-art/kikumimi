import { AdminHeader } from "@/components/AdminHeader";
import { GroupNav } from "@/components/GroupNav";
import { adminGet, requireAdmin } from "@/lib/auth";
import type { Group } from "@/lib/types";

/** グループの画面。所属していないグループは 404 の画面にする(FR-031)。 */
export default async function GroupPage({ params }: PageProps<"/admin/groups/[id]">) {
  const { id } = await params;
  const path = `/admin/groups/${id}`;
  const me = await requireAdmin(path);
  const group = await adminGet<Group>(`/api/groups/${encodeURIComponent(id)}`, path);

  return (
    <main className="admin">
      <AdminHeader email={me.email} />
      <h1>{group.name}</h1>
      <GroupNav group={group} />
    </main>
  );
}
