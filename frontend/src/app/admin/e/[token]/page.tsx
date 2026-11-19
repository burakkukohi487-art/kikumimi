import { notFound } from "next/navigation";

import { AdminHeader } from "@/components/AdminHeader";
import { JoinForm } from "@/components/JoinForm";
import { requireAdmin } from "@/lib/auth";
import { isStatus, serverGet } from "@/lib/server-api";

/**
 * 管理者用の入口。招待コードを入力して、グループへの参加を申請する。
 *
 * ログインしていなければログイン画面へ移動し、ログイン後にここへ戻る。
 * 利用者用の入口や存在しない入口は 404 の画面にする。グループ名は、正しいコードを
 * 入力するまで出さない(FR-040)。
 */
export default async function AdminEntryPage({ params }: PageProps<"/admin/e/[token]">) {
  const { token } = await params;
  const me = await requireAdmin(`/admin/e/${token}`);

  try {
    const entry = await serverGet<{ kind: string }>(`/api/entries/${encodeURIComponent(token)}`);
    if (entry.kind !== "admin") {
      notFound();
    }
  } catch (error) {
    if (isStatus(error, 404)) {
      notFound();
    }
    throw error;
  }

  // ヘッダーは画面の共通部分なので main の外に置き、本文だけを main で囲んで中央にそろえる
  return (
    <div className="admin">
      <AdminHeader me={me} />
      <main className="admin-centered">
        <h1>グループへの参加</h1>
        <p>オーナーから伝えられた招待コードを入力してください。</p>
        <JoinForm token={token} />
      </main>
    </div>
  );
}
