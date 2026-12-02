import { AdminHeader } from "@/components/AdminHeader";
import { GroupNav } from "@/components/GroupNav";
import { GroupSwitcher } from "@/components/GroupSwitcher";
import { RequestActions } from "@/components/RequestActions";
import { adminGet, requireAdmin } from "@/lib/auth";
import type { Group, JoinRequestForOwner, NameRequest } from "@/lib/types";

const dateTimeFormat = new Intl.DateTimeFormat("ja-JP", {
  timeZone: "Asia/Tokyo",
  month: "numeric",
  day: "numeric",
  hour: "2-digit",
  minute: "2-digit",
});

/**
 * 申請の画面。同名の申請と、オーナーには管理者の参加申請も表示する。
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
  // 同名の申請は、メンバーも確認して処理できる(FR-025)
  const [nameRequests, joinRequests, groups] = await Promise.all([
    adminGet<NameRequest[]>(`${groupApi}/name-requests`, path),
    group.role === "owner"
      ? adminGet<JoinRequestForOwner[]>(`${groupApi}/join-requests`, path)
      : Promise.resolve(null),
    adminGet<Group[]>("/api/groups", path),
  ]);

  return (
    <main className="admin">
      <AdminHeader me={me} />
      <GroupSwitcher groups={groups} currentId={group.id} />
      <h1>{group.name}</h1>
      <GroupNav group={group} />

      <section className="admin-card" aria-labelledby="name-requests">
        <h2 id="name-requests">登録済みの名前での利用の申請</h2>
        {nameRequests.length === 0 ? (
          <p className="admin-muted">未処理の申請はありません。</p>
        ) : (
          <>
          {/* 「入力されました」は申請があるときだけの事実なので、申請がないときは出さない */}
          <p className="admin-muted">
            登録済みの名前が、別の端末から入力されました。入力した方に確かめて、本人であれば承認し、
            別の方であれば却下してください。承認すると、それまで使っていた端末は使えなくなります。
            却下すると、フルネームやあだ名など見分けのつく名前で登録し直すよう案内します。
          </p>
          <table className="admin-table">
            <thead>
              <tr>
                <th scope="col">入力された名前</th>
                <th scope="col">申請日時</th>
                <th scope="col">操作</th>
              </tr>
            </thead>
            <tbody>
              {nameRequests.map((request) => (
                <tr key={request.id}>
                  <td>{request.name}</td>
                  <td>{dateTimeFormat.format(new Date(request.created_at))}</td>
                  <td>
                    <RequestActions
                      basePath={`${groupApi}/name-requests/${request.id}`}
                      subject={`${request.name}さん`}
                    />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          </>
        )}
      </section>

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
                <th scope="col">名前</th>
                <th scope="col">メールアドレス</th>
                <th scope="col">申請日時</th>
                <th scope="col">操作</th>
              </tr>
            </thead>
            <tbody>
              {joinRequests.map((request) => (
                <tr key={request.id}>
                  <td>{request.name}</td>
                  {/* 名前は重複しうるので、誰の申請かはメールアドレスで見分ける(FR-043) */}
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
