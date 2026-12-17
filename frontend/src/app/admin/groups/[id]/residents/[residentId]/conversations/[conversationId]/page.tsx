import Link from "next/link";

import { AdminHeader } from "@/components/AdminHeader";
import { GroupNav } from "@/components/GroupNav";
import { adminGet, requireAdmin } from "@/lib/auth";
import { dateTimeFormat, endReasonLabel, timeFormat } from "@/lib/conversation-format";
import type { ConversationDetail, Group } from "@/lib/types";

const SENDER_LABEL = { ai: "AI", resident: "利用者" } as const;

/**
 * 会話の全文(002 の US4)。
 *
 * 会話中でも自動では更新しない(C13)。見ている間に内容が動くと読みにくく、
 * 最新を見たいときは開き直せば足りるためである。
 */
export default async function ConversationPage({
  params,
}: PageProps<"/admin/groups/[id]/residents/[residentId]/conversations/[conversationId]">) {
  const { id, residentId, conversationId } = await params;
  const residentPath = `/admin/groups/${id}/residents/${residentId}`;
  const path = `${residentPath}/conversations/${conversationId}`;
  const me = await requireAdmin(path);
  const groupApi = `/api/groups/${encodeURIComponent(id)}`;
  const [group, conversation] = await Promise.all([
    adminGet<Group>(groupApi, path),
    adminGet<ConversationDetail>(
      `${groupApi}/residents/${encodeURIComponent(residentId)}/conversations/${encodeURIComponent(conversationId)}`,
      path,
    ),
  ]);
  const ongoing = conversation.ended_at === null;

  return (
    <main className="admin">
      <AdminHeader me={me} />
      <h1>{group.name}</h1>
      <GroupNav group={group} />

      <section className="admin-card" aria-labelledby="conversation">
        <h2 id="conversation">
          {conversation.resident.name}さんの会話(
          {dateTimeFormat.format(new Date(conversation.started_at))})
        </h2>
        <p>
          <Link href={residentPath}>会話の一覧に戻る</Link>
        </p>
        <p>終わり方:{endReasonLabel(conversation.end_reason)}</p>
        {ongoing && <p role="status">会話中です。最新の内容は開き直すと表示されます</p>}
        <ol className="admin-conversation">
          {conversation.messages.map((message, index) => (
            <li key={index} className={`admin-message ${message.role}`}>
              <span className="admin-muted">
                {SENDER_LABEL[message.role]}・
                <time dateTime={message.created_at}>
                  {timeFormat.format(new Date(message.created_at))}
                </time>
              </span>
              <p>
                {message.content}
                {message.interrupted && <span className="admin-muted">(途中で止まりました)</span>}
              </p>
            </li>
          ))}
        </ol>
      </section>
    </main>
  );
}
