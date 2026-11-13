import { AdminHeader } from "@/components/AdminHeader";
import { GroupNav } from "@/components/GroupNav";
import { RequestActions } from "@/components/RequestActions";
import { adminGet, requireAdmin } from "@/lib/auth";
import type { Group, JoinRequestForOwner } from "@/lib/types";

const dateTimeFormat = new Intl.DateTimeFormat("ja-JP", {
  timeZone: "Asia/Tokyo",
  month: "numeric",
  day: "numeric",
  hour: "2-digit",
  minute: "2-digit",
});

/**
 * 申請の画面。オーナーには、管理者の参加申請を表示する。
 *
 * 参加申請の一覧は API がオーナーにだけ返すので(FR-041)、メンバーでは取得しない。
 */
export default async function RequestsPage({
  params,
}: PageProps<"/admin/groups/[id]/requests">) {
  const { id } = await params;
  const path = `/admin/groups/${id}/requests`;
  const me = await requireAdmin(path);
  const groupApi = `/api/groups/${encodeURIComponent(id)}`;
  const group = await adminGet<Group>(groupApi, path);
  const joinRequests =
    group.role === "owner"
      ? await adminGet<JoinRequestForOwner[]>(`${groupApi}/join-requests`, path)
      : null;

  return (
    <main className="admin">
      <AdminHeader email={me.email} />
      <h1>{group.name}</h1>
      <GroupNav group={group} />

      <section className="admin-card" aria-labelledby="join-requests">
        <h2 id="join-requests">管理者の参加申請</h2>
        {joinRequests === null ? (
          <p className="admin-muted">参加申請の確認と承認は、オーナーが行います。</p>
        ) : joinRequests.length === 0 ? (
          <p className="admin-muted">未処理の参加申請はありません。</p>
        ) : (
          <table className="admin-table">
            <thead>
              <tr>
                <th scope="col">メールアドレス</th>
                <th scope="col">申請日時</th>
                <th scope="col">操作</th>
              </tr>
            </thead>
            <tbody>
              {joinRequests.map((request) => (
                <tr key={request.id}>
                  <td>{request.email}</td>
                  <td>{dateTimeFormat.format(new Date(request.created_at))}</td>
                  <td>
                    <RequestActions
                      basePath={`${groupApi}/join-requests/${request.id}`}
                      subject={request.email}
                    />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>
    </main>
  );
}
