import { AdminHeader } from "@/components/AdminHeader";
import { GroupNav } from "@/components/GroupNav";
import { GroupSwitcher } from "@/components/GroupSwitcher";
import { RemoveMemberButton } from "@/components/RemoveMemberButton";
import { RoleButton } from "@/components/RoleButton";
import { adminGet, requireAdmin } from "@/lib/auth";
import type { Group, Member } from "@/lib/types";

const ROLE_LABEL = { owner: "オーナー", member: "メンバー" } as const;

/**
 * メンバーの画面。所属する管理者の一覧と、オーナー権限の付与と取り消し。
 *
 * 一覧は所属する全員が見られる。付与と取り消しのボタンはオーナーにだけ出す
 * (FR-041)。ボタンを隠すだけでは足りないので、API もオーナー以外を拒否する(FR-033)。
 * 自分の権限を取り消した直後は、取得し直した画面でボタンが消える。
 */
export default async function MembersPage({ params }: PageProps<"/admin/groups/[id]/members">) {
  const { id } = await params;
  const path = `/admin/groups/${id}/members`;
  const me = await requireAdmin(path);
  const groupApi = `/api/groups/${encodeURIComponent(id)}`;
  const group = await adminGet<Group>(groupApi, path);
  const [members, groups] = await Promise.all([
    adminGet<Member[]>(`${groupApi}/members`, path),
    adminGet<Group[]>("/api/groups", path),
  ]);
  const isOwner = group.role === "owner";

  return (
    <main className="admin">
      <AdminHeader me={me} />
      <GroupSwitcher groups={groups} currentId={group.id} />
      <h1>{group.name}</h1>
      <GroupNav group={group} />

      <section className="admin-card" aria-labelledby="members">
        <h2 id="members">メンバー</h2>
        <p className="admin-muted">
          オーナーは、管理者の招待と承認、オーナー権限の付与と取り消し、グループから外す操作を行えます。
          自分でグループを抜けることは、誰でもできます。グループには1名以上のオーナーが必要です。
        </p>
        <table className="admin-table">
          <thead>
            <tr>
              <th scope="col">名前</th>
              <th scope="col">メールアドレス</th>
              <th scope="col">役割</th>
              {/* 自分の行の「グループを抜ける」は全員が使うので、操作の列は全員に出す */}
              <th scope="col">操作</th>
            </tr>
          </thead>
          <tbody>
            {members.map((member) => {
              const isSelf = member.admin_id === me.id;
              return (
                <tr key={member.admin_id}>
                  <td>
                    {member.name}
                    {isSelf && <span className="admin-muted">(自分)</span>}
                  </td>
                  {/* 名前が重なっても見分けられるよう、メールアドレスも並べる(FR-043) */}
                  <td>{member.email}</td>
                  <td>{ROLE_LABEL[member.role]}</td>
                  <td>
                    <div className="admin-row">
                      {isOwner && (
                        <RoleButton
                          groupId={group.id}
                          adminId={member.admin_id}
                          email={member.email}
                          role={member.role}
                        />
                      )}
                      {isSelf ? (
                        <RemoveMemberButton
                          groupId={group.id}
                          groupName={group.name}
                          target={{ kind: "self" }}
                        />
                      ) : (
                        isOwner && (
                          <RemoveMemberButton
                            groupId={group.id}
                            groupName={group.name}
                            target={{
                              kind: "other",
                              adminId: member.admin_id,
                              label: `${member.name}(${member.email})さん`,
                            }}
                          />
                        )
                      )}
                    </div>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </section>
    </main>
  );
}
