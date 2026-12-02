import { AdminHeader } from "@/components/AdminHeader";
import { CopyButton } from "@/components/CopyButton";
import { EntryCodeActions } from "@/components/EntryCodeActions";
import { EntryQrCode } from "@/components/EntryQrCode";
import { GroupNav } from "@/components/GroupNav";
import { GroupSwitcher } from "@/components/GroupSwitcher";
import { adminGet, requireAdmin } from "@/lib/auth";
import type { DisabledReason, Entries, EntryStatus, Group } from "@/lib/types";

const STATUS_LABEL: Record<EntryStatus, string> = {
  not_issued: "未発行",
  active: "有効",
  disabled: "無効",
};

const timeFormat = new Intl.DateTimeFormat("ja-JP", {
  timeZone: "Asia/Tokyo",
  month: "numeric",
  day: "numeric",
  hour: "2-digit",
  minute: "2-digit",
});

/** コードの状態と、使えないときの理由。 */
function CodeStatus({ status, reason }: { status: EntryStatus; reason: DisabledReason }) {
  return (
    <>
      <p>
        状態: <strong>{STATUS_LABEL[status]}</strong>
      </p>
      {reason === "too_many_failures" && (
        <p className="admin-notice">
          コードの入力ミスが5回続いたため、無効になりました。再発行すると、また使えるようになります。
        </p>
      )}
    </>
  );
}

/** 招待コードと、そのコピーのボタン。コードがないときは、コピーするものがないのでボタンを出さない。 */
function EntryCode({ code, label }: { code: string | null; label: string }) {
  return (
    <div className="admin-row">
      <span>
        コード: <span className="admin-code">{code ?? "(なし)"}</span>
      </span>
      {code !== null && <CopyButton value={code} label={label} />}
    </div>
  );
}

/** 入口のリンクと、そのコピーのボタン。 */
function EntryLink({ url, label }: { url: string; label: string }) {
  return (
    <div className="admin-row">
      <span>
        リンク: <span className="admin-url">{url}</span>
      </span>
      <CopyButton value={url} label={label} />
    </div>
  );
}

/**
 * 招待コードの画面。入口のリンクと QR、コードを表示し、発行と無効化を行う。
 *
 * 管理者用の入口は、API がオーナーにだけ返す(FR-039)。ここではその有無で出し分ける。
 */
export default async function InvitesPage({ params }: PageProps<"/admin/groups/[id]/invites">) {
  const { id } = await params;
  const path = `/admin/groups/${id}/invites`;
  const me = await requireAdmin(path);
  const groupApi = `/api/groups/${encodeURIComponent(id)}`;
  const group = await adminGet<Group>(groupApi, path);
  const [entries, groups] = await Promise.all([
    adminGet<Entries>(`${groupApi}/entries`, path),
    adminGet<Group[]>("/api/groups", path),
  ]);
  const { resident, admin } = entries;

  return (
    <main className="admin">
      <AdminHeader me={me} />
      <GroupSwitcher groups={groups} currentId={group.id} />
      <h1>{group.name}</h1>
      <GroupNav group={group} />

      <section className="admin-card" aria-labelledby="resident-entry">
        <h2 id="resident-entry">利用者用の入口</h2>
        <p className="admin-muted">
          利用者の端末でこのリンクを開き、ユーザー名とコードを入力すると利用を始められます。
        </p>
        <CodeStatus status={resident.status} reason={resident.disabled_reason} />
        <EntryCode code={resident.code} label="利用者用のコード" />
        <EntryLink url={resident.url} label="利用者用の入口のリンク" />
        <EntryQrCode value={resident.url} label="利用者用の入口の QR コード" />
        <EntryCodeActions groupId={group.id} kind="resident" hasCode={resident.code !== null} />

        <h3 id="prefilled-entry">展示用(コード入り)</h3>
        {resident.prefilled_url ? (
          <>
            <p className="admin-muted">
              コードを入力済みにして開く入口です。ユーザー名を入れるだけで始められます。
              コードを再発行または無効にすると使えなくなるので、印刷せずに画面で見せることをおすすめします。
            </p>
            <EntryLink
              url={resident.prefilled_url}
              label="展示用(コード入り)の入口のリンク"
            />
            <EntryQrCode
              value={resident.prefilled_url}
              label="展示用(コード入り)の入口の QR コード"
            />
          </>
        ) : (
          <p className="admin-muted">コードを発行すると、コード入りの入口を表示します。</p>
        )}
      </section>

      {admin && (
        <section className="admin-card" aria-labelledby="admin-entry">
          <h2 id="admin-entry">管理者用の入口</h2>
          <p className="admin-muted">
            招待する管理者にリンクとコードを伝えます。コードは発行から30分だけ使えます。
            申請が届いたら、申請の画面で承認してください。
          </p>
          <CodeStatus status={admin.status} reason={admin.disabled_reason} />
          <EntryCode code={admin.code} label="管理者用のコード" />
          {/* 期限切れのコードは API が返さない(FR-048)。有効な間だけ期限を出す */}
          {admin.expires_at && admin.status === "active" && (
            <p>有効期限: {timeFormat.format(new Date(admin.expires_at))}</p>
          )}
          <EntryLink url={admin.url} label="管理者用の入口のリンク" />
          <EntryQrCode value={admin.url} label="管理者用の入口の QR コード" />
          <EntryCodeActions groupId={group.id} kind="admin" hasCode={admin.code !== null} />
        </section>
      )}
    </main>
  );
}
