import { AdminHeader } from "@/components/AdminHeader";
import { CreateGroupForm } from "@/components/CreateGroupForm";
import { requireAdmin } from "@/lib/auth";

/** グループ作成の画面。 */
export default async function NewGroupPage() {
  const me = await requireAdmin("/admin/groups/new");
  return (
    <main className="admin">
      <AdminHeader email={me.email} />
      <h1>グループを作成する</h1>
      <p className="admin-muted">作成したあなたが、このグループのオーナーになります。</p>
      <CreateGroupForm />
    </main>
  );
}
