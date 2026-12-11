"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";

import { api, ApiError, isStaleView } from "@/lib/api";
import { adminMessage, wishCategoryLabels } from "@/lib/messages";
import type { Page, WishItem, WishStatus } from "@/lib/types";

// 施設は日本にあるので、ブラウザのタイムゾーンにかかわらず日本の日時で表示する
const dateTimeFormat = new Intl.DateTimeFormat("ja-JP", {
  timeZone: "Asia/Tokyo",
  month: "numeric",
  day: "numeric",
  hour: "2-digit",
  minute: "2-digit",
});

// API の既定と同じ件数ずつ読む(research R8)
const PAGE_SIZE = 50;

// ほかの管理者が先に操作していたときのエラー(research R5)
const CONFLICTS = new Set(["already_done", "already_open"]);

type Props = {
  groupId: string;
  status: WishStatus;
  /** サーバーで取得した最初の50件。 */
  initial: Page<WishItem>;
};

function formatDate(value: string): string {
  return dateTimeFormat.format(new Date(value));
}

/**
 * 要望の一覧と、対応の操作(005 US2、US3。FR-009〜012)。
 *
 * 最初の50件はサーバーで取得し、「さらに表示」で続きを読み込む。読み込みの間に新しい要望が
 * 届くと、件数で区切った続きに前のページの行が混ざりうるので、ID で重複を除く(research R8)。
 *
 * 対応済みにしたり戻したりすると、行は反対側の一覧へ移るので、画面ごと取得し直す。
 * ほかの管理者が先に操作していた(409)ときも取得し直すが、そのことを伝える文言は残す。
 * 取得し直した値は props で届くので、コンポーネントを作り直さずに行だけを差し替え、
 * 文言が一緒に消えないようにしている(001 の RequestActions で起きた問題を避けるため)。
 */
export function WishList({ groupId, status, initial }: Props) {
  const router = useRouter();
  const [source, setSource] = useState(initial);
  const [items, setItems] = useState(initial.items);
  const [hasMore, setHasMore] = useState(initial.has_more);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const base = `/api/groups/${encodeURIComponent(groupId)}/wishes`;

  // サーバーで取得し直した値が届いたら、読み込んだ続きを捨てて最初の50件から表示し直す
  if (source !== initial) {
    setSource(initial);
    setItems(initial.items);
    setHasMore(initial.has_more);
  }

  async function loadMore() {
    setBusy(true);
    setError(null);
    try {
      const query = new URLSearchParams({
        status,
        offset: String(items.length),
        limit: String(PAGE_SIZE),
      });
      const page = await api<Page<WishItem>>(`${base}?${query}`);
      setItems((current) => {
        const seen = new Set(current.map((item) => item.id));
        return [...current, ...page.items.filter((item) => !seen.has(item.id))];
      });
      setHasMore(page.has_more);
    } catch (e) {
      if (isStaleView(e)) {
        // グループから外された。取得し直して、グループが見つからない画面にする
        router.refresh();
        return;
      }
      setError(adminMessage("unknown_error"));
    } finally {
      setBusy(false);
    }
  }

  async function change(wish: WishItem) {
    setBusy(true);
    setError(null);
    try {
      await api(`${base}/${encodeURIComponent(wish.id)}/${status === "open" ? "done" : "reopen"}`, {
        method: "POST",
      });
      router.refresh();
    } catch (e) {
      const code = e instanceof ApiError ? e.code : "unknown_error";
      setError(adminMessage(code));
      // 先に操作されていた、対象が消えた、グループから外された、のどれも今の表示が古い
      if (CONFLICTS.has(code) || isStaleView(e)) {
        router.refresh();
      }
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      {error && (
        <p className="admin-error" role="alert">
          {error}
        </p>
      )}
      {items.length === 0 ? (
        <p className="admin-muted">
          {status === "open" ? "未対応" : "対応済み"}のおねがいはありません。
        </p>
      ) : (
        <table className="admin-table">
          <thead>
            <tr>
              <th scope="col">利用者</th>
              <th scope="col">おねがい</th>
              <th scope="col">ひとこと</th>
              <th scope="col">送った日時</th>
              {status === "done" && <th scope="col">対応</th>}
              <th scope="col">操作</th>
            </tr>
          </thead>
          <tbody>
            {items.map((wish) => (
              <tr key={wish.id}>
                <td>{wish.resident.name}</td>
                <td>{wishCategoryLabels[wish.category]}</td>
                <td>{wish.note ?? <span className="admin-muted">なし</span>}</td>
                <td>{formatDate(wish.created_at)}</td>
                {status === "done" && (
                  <td>
                    {wish.done_by?.name}
                    {wish.done_at && <> ({formatDate(wish.done_at)})</>}
                  </td>
                )}
                <td>
                  <button
                    className={status === "open" ? "admin-button" : "admin-button secondary"}
                    type="button"
                    disabled={busy}
                    onClick={() => change(wish)}
                    // 同じ名前のボタンが行の数だけ並ぶので、読み上げで誰の要望か分かるようにする
                    aria-label={`${wish.resident.name}さんのおねがいを${status === "open" ? "対応済みにする" : "未対応に戻す"}`}
                  >
                    {status === "open" ? "対応済みにする" : "未対応に戻す"}
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {hasMore && (
        <div className="admin-row">
          <button className="admin-button secondary" type="button" onClick={loadMore} disabled={busy}>
            さらに表示
          </button>
        </div>
      )}
    </>
  );
}
