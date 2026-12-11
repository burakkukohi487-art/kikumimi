"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";

import { api, isStaleView } from "@/lib/api";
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

type Props = {
  groupId: string;
  status: WishStatus;
  /** サーバーで取得した最初の50件。 */
  initial: Page<WishItem>;
};

/**
 * 要望の一覧(005 US2。FR-012)。
 *
 * 最初の50件はサーバーで取得し、「さらに表示」で続きを読み込む。読み込みの間に新しい要望が
 * 届くと、件数で区切った続きに前のページの行が混ざりうるので、ID で重複を除く(research R8)。
 */
export function WishList({ groupId, status, initial }: Props) {
  const router = useRouter();
  const [items, setItems] = useState(initial.items);
  const [hasMore, setHasMore] = useState(initial.has_more);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function loadMore() {
    setLoading(true);
    setError(null);
    try {
      const query = new URLSearchParams({
        status,
        offset: String(items.length),
        limit: String(PAGE_SIZE),
      });
      const page = await api<Page<WishItem>>(
        `/api/groups/${encodeURIComponent(groupId)}/wishes?${query}`,
      );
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
      setLoading(false);
    }
  }

  if (items.length === 0) {
    return (
      <p className="admin-muted">
        {status === "open" ? "未対応" : "対応済み"}のおねがいはありません。
      </p>
    );
  }

  return (
    <>
      <table className="admin-table">
        <thead>
          <tr>
            <th scope="col">利用者</th>
            <th scope="col">おねがい</th>
            <th scope="col">ひとこと</th>
            <th scope="col">送った日時</th>
          </tr>
        </thead>
        <tbody>
          {items.map((wish) => (
            <tr key={wish.id}>
              <td>{wish.resident.name}</td>
              <td>{wishCategoryLabels[wish.category]}</td>
              <td>{wish.note ?? <span className="admin-muted">なし</span>}</td>
              <td>{dateTimeFormat.format(new Date(wish.created_at))}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {error && (
        <p className="admin-error" role="alert">
          {error}
        </p>
      )}
      {hasMore && (
        <div className="admin-row">
          <button
            className="admin-button secondary"
            type="button"
            onClick={loadMore}
            disabled={loading}
          >
            さらに表示
          </button>
        </div>
      )}
    </>
  );
}
