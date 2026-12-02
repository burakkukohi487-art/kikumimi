import { AdminHeader } from "@/components/AdminHeader";
import { CreateGroupForm } from "@/components/CreateGroupForm";
import { requireAdmin } from "@/lib/auth";

/**
 * グループ作成の画面。
 *
 * 入力欄が1つだけの短い画面なので、ログインや参加の申請の画面と同じく本文を中央に置く。
 * ヘッダーは画面の共通部分なので main の外に出す。
 */
export default async function NewGroupPage() {
  const me = await requireAdmin("/admin/groups/new");
  return (
    <div className="admin">
      <AdminHeader me={me} />
      <main className="admin-centered">
        <h1>グループを作成する</h1>
        <p className="admin-muted">作成したあなたが、このグループのオーナーになります。</p>
        <CreateGroupForm />
      </main>
    </div>
  );
}
