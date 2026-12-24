import Link from "next/link";

import { AdminHeader } from "@/components/AdminHeader";
import { GroupNav } from "@/components/GroupNav";
import { GroupSwitcher } from "@/components/GroupSwitcher";
import { NotificationBanner } from "@/components/NotificationBanner";
import { RemoveResidentButton } from "@/components/RemoveResidentButton";
import { adminGet, requireAdmin } from "@/lib/auth";
import type { Group, Notifications, ResidentSummary } from "@/lib/types";

// 施設は日本にあるので、サーバーのタイムゾーンにかかわらず日本の日付で表示する
const dateFormat = new Intl.DateTimeFormat("ja-JP", {
  timeZone: "Asia/Tokyo",
  year: "numeric",
  month: "numeric",
  day: "numeric",
});

/**
 * グループの画面。利用者の一覧を表示する。
 *
 * 所属していないグループは 404 の画面にする(FR-031)。一覧は API が所属を確かめて返すので、
 * ここでは表示するだけである(FR-033)。
 */
export default async function GroupPage({ params }: PageProps<"/admin/groups/[id]">) {
  const { id } = await params;
  const path = `/admin/groups/${id}`;
  const me = await requireAdmin(path);
  const groupApi = `/api/groups/${encodeURIComponent(id)}`;
  const group = await adminGet<Group>(groupApi, path);
  const [residents, groups, notifications] = await Promise.all([
    adminGet<ResidentSummary[]>(`${groupApi}/residents`, path),
    adminGet<Group[]>("/api/groups", path),
    adminGet<Notifications>(`${groupApi}/notifications`, path),
  ]);

  return (
    <main className="admin">
      <AdminHeader me={me} />
      <GroupSwitcher groups={groups} currentId={group.id} />
      <h1>{group.name}</h1>
      <GroupNav group={group} />
      <NotificationBanner
        // サーバーで取得し直した値が変わったら作り直し、30秒ごとの取得の結果より優先する
        key={JSON.stringify(notifications)}
        groupId={group.id}
        role={group.role}
        initial={notifications}
      />

      <section className="admin-card" aria-labelledby="residents">
        <h2 id="residents">利用者</h2>
        {residents.length === 0 ? (
          <p>
            まだ利用者がいません。
            <Link href={`${path}/invites`}>招待コード</Link>
            の画面にある利用者用の入口とコードで、利用者を登録できます。
          </p>
        ) : (
          <table className="admin-table">
            <thead>
              <tr>
                <th scope="col">ユーザー名</th>
                <th scope="col">登録日</th>
                <th scope="col">操作</th>
              </tr>
            </thead>
            <tbody>
              {residents.map((resident) => (
                <tr key={resident.id}>
                  <td>
                    {/* 名前から会話の一覧を開く(002 の US4) */}
                    <Link href={`${path}/residents/${resident.id}`}>{resident.name}</Link>
                  </td>
                  <td>{dateFormat.format(new Date(resident.created_at))}</td>
                  <td>
                    {/* 利用者の登録や変更は、メンバーも行える(FR-041) */}
                    <RemoveResidentButton
                      groupId={group.id}
                      residentId={resident.id}
                      name={resident.name}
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
