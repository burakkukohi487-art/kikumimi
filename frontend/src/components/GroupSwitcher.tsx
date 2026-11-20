"use client";

import { useRouter } from "next/navigation";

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
 * リンクを横に並べると、グループが増えたときに画面からはみ出すので、プルダウンで選ぶ。
 * 選んだら移動するので、画面の準備ができるまでは操作させない。
 * 所属が1つだけなら、切り替える先がないので何も出さない。
 */
export function GroupSwitcher({ groups, currentId }: Props) {
  const router = useRouter();
  const hydrated = useHydrated();
  if (groups.length < 2) {
    return null;
  }
  // label の中に select を入れると、選択中のグループ名まで名前に含まれるので、id で結ぶ
  return (
    <div className="admin-row">
      <label className="admin-muted" htmlFor="group-switcher">
        グループ
      </label>
      <select
        id="group-switcher"
        className="admin-input"
        disabled={!hydrated}
        value={currentId}
        onChange={(event) => router.push(`/admin/groups/${event.target.value}`)}
      >
        {groups.map((group) => (
          <option key={group.id} value={group.id}>
            {group.name}
          </option>
        ))}
      </select>
    </div>
  );
}
