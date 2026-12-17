import Link from "next/link";

import { AdminHeader } from "@/components/AdminHeader";
import { GroupNav } from "@/components/GroupNav";
import { adminGet, requireAdmin } from "@/lib/auth";
import { dateTimeFormat, endReasonLabel } from "@/lib/conversation-format";
import type { ConversationList, Group } from "@/lib/types";

/**
 * 利用者の会話の一覧(002 の US4)。
 *
 * 他のグループの利用者や存在しない利用者は、API が 404 を返すので 404 の画面にする(FR-029)。
 */
export default async function ResidentConversationsPage({
  params,
}: PageProps<"/admin/groups/[id]/residents/[residentId]">) {
  const { id, residentId } = await params;
  const path = `/admin/groups/${id}/residents/${residentId}`;
  const me = await requireAdmin(path);
  const groupApi = `/api/groups/${encodeURIComponent(id)}`;
  const [group, list] = await Promise.all([
    adminGet<Group>(groupApi, path),
    adminGet<ConversationList>(
      `${groupApi}/residents/${encodeURIComponent(residentId)}/conversations`,
      path,
    ),
  ]);

  return (
    <main className="admin">
      <AdminHeader me={me} />
      <h1>{group.name}</h1>
      <GroupNav group={group} />

      <section className="admin-card" aria-labelledby="conversations">
        <h2 id="conversations">{list.resident.name}さんの会話</h2>
        <p>
          <Link href={`/admin/groups/${group.id}`}>利用者の一覧に戻る</Link>
        </p>
        {list.conversations.length === 0 ? (
          <p>まだ会話はありません。</p>
        ) : (
          <table className="admin-table">
            <thead>
              <tr>
                <th scope="col">開始日時</th>
                <th scope="col">往復数</th>
                <th scope="col">終わり方</th>
              </tr>
            </thead>
            <tbody>
              {list.conversations.map((conversation) => (
                <tr key={conversation.id}>
                  <td>
                    <Link href={`${path}/conversations/${conversation.id}`}>
                      {dateTimeFormat.format(new Date(conversation.started_at))}
                    </Link>
                  </td>
                  <td>{conversation.turns}</td>
                  <td>{endReasonLabel(conversation.end_reason)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>
    </main>
  );
}
