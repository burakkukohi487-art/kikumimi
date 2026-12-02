import Link from "next/link";

import { AdminHeader } from "@/components/AdminHeader";
import { adminGet, requireAdmin } from "@/lib/auth";
import { adminMessage } from "@/lib/messages";
import type { Group, MyJoinRequest } from "@/lib/types";

const ROLE_LABEL = { owner: "オーナー", member: "メンバー" } as const;

/**
 * 管理画面のトップ。所属するグループの一覧と、自分の参加申請の状態を表示する。
 *
 * 別のタブでアカウントが切り替わったときは、`AccountWatcher` が `?notice=account_switched`
 * を付けてここへ移すので、何が起きたかを案内する。
 */
export default async function AdminHome({ searchParams }: PageProps<"/admin">) {
  const { notice } = await searchParams;
  const me = await requireAdmin("/admin");
  const [groups, joinRequests] = await Promise.all([
    adminGet<Group[]>("/api/groups", "/admin"),
    adminGet<MyJoinRequest[]>("/api/me/join-requests", "/admin"),
  ]);
  // 承認された申請は、グループの一覧に出るので、ここには出さない
  const waiting = joinRequests.filter((request) => request.status !== "approved");

  return (
    <main className="admin">
      <AdminHeader me={me} />
      {notice === "account_switched" && (
        <p className="admin-notice" role="status">
          {adminMessage("account_switched")}({me.email})。
        </p>
      )}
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

      {waiting.length > 0 && (
        <section className="admin-card" aria-labelledby="my-join-requests">
          <h2 id="my-join-requests">参加の申請</h2>
          {/* 承認されるまで、グループへのリンクは出さない。開いても 404 になるだけである */}
          <ul>
            {waiting.map((request) => (
              <li key={request.id}>
                「{request.group_name}」:{" "}
                {request.status === "pending"
                  ? "確認待ち(オーナーが承認すると、グループを開けるようになります)"
                  : "却下されました(オーナーに新しい招待コードをもらうと、もう一度申請できます)"}
              </li>
            ))}
          </ul>
        </section>
      )}

      <p>
        <Link href="/admin/groups/new">グループを作成する</Link>
      </p>
    </main>
  );
}
