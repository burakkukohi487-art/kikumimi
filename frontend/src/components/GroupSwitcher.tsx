"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useRef } from "react";

import { useHydrated } from "@/lib/hydration";
import type { Group } from "@/lib/types";

type Props = {
  /** 所属するすべてのグループ。 */
  groups: Group[];
  /** 今表示しているグループの ID。 */
  currentId: string;
};

/**
 * 所属するグループの間を移動する(FR-008)。
 *
 * プルダウンは長いグループ名が切れ、タッチ操作では選び間違えやすいので、モーダルの一覧から選ぶ。
 * 移動先は今と同じ画面(招待コード、申請など)にし、グループを比べながら作業できるようにする。
 * ネイティブの `<dialog>` を使い、フォーカスの閉じ込めと Esc での閉じを任せる。
 * 所属が1つだけなら、切り替える先がないので何も出さない。
 */
export function GroupSwitcher({ groups, currentId }: Props) {
  const pathname = usePathname();
  const hydrated = useHydrated();
  const dialogRef = useRef<HTMLDialogElement>(null);
  if (groups.length < 2) {
    return null;
  }

  // `/admin/groups/<id>` の後ろ(`/invites` など)を残して、グループの ID だけを差し替える
  const base = `/admin/groups/${currentId}`;
  const suffix = pathname.startsWith(base) ? pathname.slice(base.length) : "";
  const current = groups.find((group) => group.id === currentId);

  function close() {
    dialogRef.current?.close();
  }

  return (
    <div className="admin-row">
      <span className="admin-muted">グループ: {current?.name}</span>
      <button
        className="admin-button secondary"
        type="button"
        disabled={!hydrated}
        aria-haspopup="dialog"
        onClick={() => dialogRef.current?.showModal()}
      >
        グループを切り替える
      </button>
      <dialog
        ref={dialogRef}
        className="admin-dialog"
        aria-labelledby="group-switcher-title"
        // 背景(dialog 自身)を押したら閉じる。中身を押したときは target が子要素になる
        onClick={(event) => {
          if (event.target === event.currentTarget) {
            close();
          }
        }}
      >
        <div className="admin-dialog-body">
          <h2 id="group-switcher-title">グループを選ぶ</h2>
          <ul className="admin-dialog-list">
            {groups.map((group) => {
              const isCurrent = group.id === currentId;
              return (
                <li key={group.id}>
                  <Link
                    className="admin-dialog-item"
                    href={`/admin/groups/${group.id}${suffix}`}
                    aria-current={isCurrent ? "page" : undefined}
                    onClick={close}
                  >
                    {group.name}
                    {isCurrent && <span className="admin-muted">(表示中)</span>}
                  </Link>
                </li>
              );
            })}
          </ul>
          <div className="admin-row">
            <button className="admin-button secondary" type="button" onClick={close}>
              閉じる
            </button>
          </div>
        </div>
      </dialog>
    </div>
  );
}
