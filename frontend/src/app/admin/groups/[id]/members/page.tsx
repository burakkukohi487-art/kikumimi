import { AdminHeader } from "@/components/AdminHeader";
import { GroupNav } from "@/components/GroupNav";
import { RoleButton } from "@/components/RoleButton";
import { adminGet, requireAdmin } from "@/lib/auth";
import { adminMessage } from "@/lib/messages";
import { isStatus } from "@/lib/server-api";
import type { Group, Member } from "@/lib/types";

const ROLE_LABEL = { owner: "オーナー", member: "メンバー" } as const;

/**
 * メンバーの画面。所属する管理者の一覧と、オーナー権限の付与と取り消し。
 *
 * 一覧は API がオーナーにだけ返す(FR-041)。メンバーが URL を直接開いたときや、
 * 自分の権限を取り消した直後は、権限がないことを案内する。
 */
export default async function MembersPage({ params }: PageProps<"/admin/groups/[id]/members">) {
  const { id } = await params;
  const path = `/admin/groups/${id}/members`;
  const me = await requireAdmin(path);
  const groupApi = `/api/groups/${encodeURIComponent(id)}`;
  const group = await adminGet<Group>(groupApi, path);

  let members: Member[] | null;
  try {
    members = await adminGet<Member[]>(`${groupApi}/members`, path);
  } catch (error) {
    if (!isStatus(error, 403)) {
      throw error;
    }
    members = null;
  }

  return (
    <main className="admin">
      <AdminHeader email={me.email} />
      <h1>{group.name}</h1>
      <GroupNav group={group} />

      <section className="admin-card" aria-labelledby="members">
        <h2 id="members">メンバー</h2>
        {members === null ? (
          <p className="admin-notice">{adminMessage("owner_required")}。</p>
        ) : (
          <>
            <p className="admin-muted">
              オーナーは、管理者の招待と承認、オーナー権限の付与と取り消しを行えます。
              グループには1名以上のオーナーが必要です。
            </p>
            <table className="admin-table">
              <thead>
                <tr>
                  <th scope="col">メールアドレス</th>
                  <th scope="col">役割</th>
                  <th scope="col">操作</th>
                </tr>
              </thead>
              <tbody>
                {members.map((member) => (
                  <tr key={member.admin_id}>
                    <td>
                      {member.email}
                      {member.admin_id === me.id && <span className="admin-muted">(自分)</span>}
                    </td>
                    <td>{ROLE_LABEL[member.role]}</td>
                    <td>
                      <RoleButton
                        groupId={group.id}
                        adminId={member.admin_id}
                        email={member.email}
                        role={member.role}
                      />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </>
        )}
      </section>
    </main>
  );
}
