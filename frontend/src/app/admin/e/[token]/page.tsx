import Link from "next/link";

import { AdminHeader } from "@/components/AdminHeader";
import { JoinForm } from "@/components/JoinForm";
import { adminGet, requireAdmin } from "@/lib/auth";
import type { JoinStatus } from "@/lib/types";

/**
 * 管理者用の入口。招待コードを入力して、グループへの参加を申請する。
 *
 * ログインしていなければログイン画面へ移動し、ログイン後にここへ戻る。
 * 利用者用の入口や存在しない入口は 404 の画面にする。
 *
 * 参加済みや申請中の管理者には、コードを入力する前にその状態を伝え、入力欄は出さない
 * (FR-045)。コードを入れて初めて分かるのでは、手間がかかるうえ入力ミスにもつながる。
 * グループ名は、すでに知っている管理者にだけ出す(FR-040)。
 */
export default async function AdminEntryPage({ params }: PageProps<"/admin/e/[token]">) {
  const { token } = await params;
  const path = `/admin/e/${token}`;
  const me = await requireAdmin(path);
  // 利用者用の入口と存在しない入口は、API が 404 を返し、adminGet が 404 の画面にする
  const status = await adminGet<JoinStatus>(`/api/entries/${encodeURIComponent(token)}/join`, path);

  // ヘッダーは画面の共通部分なので main の外に置き、本文だけを main で囲んで中央にそろえる
  return (
    <div className="admin">
      <AdminHeader me={me} />
      <main className="admin-centered">
        <h1>グループへの参加</h1>
        {status.status === "already_member" ? (
          <section className="admin-card" role="status">
            <p>すでに「{status.group_name}」に参加しています。</p>
            <p>
              <Link href={`/admin/groups/${status.group_id}`}>グループを開く</Link>
            </p>
          </section>
        ) : status.status === "pending" ? (
          <section className="admin-card" role="status">
            <p>
              「{status.group_name}」への参加を申請中です。オーナーが承認すると、グループを開けるようになります。
            </p>
            <p>
              <Link href="/admin">管理画面のトップへ</Link>
            </p>
          </section>
        ) : (
          <>
            <p>オーナーから伝えられた招待コードを入力してください。</p>
            <JoinForm token={token} />
          </>
        )}
      </main>
    </div>
  );
}
