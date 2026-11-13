import Link from "next/link";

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
 * 所属が1つだけなら、切り替える先がないので何も出さない。
 */
export function GroupSwitcher({ groups, currentId }: Props) {
  if (groups.length < 2) {
    return null;
  }
  return (
    <nav className="admin-nav" aria-label="グループの切り替え">
      <span className="admin-muted">グループ:</span>
      {groups.map((group) =>
        group.id === currentId ? (
          <strong key={group.id} aria-current="page">
            {group.name}
          </strong>
        ) : (
          <Link key={group.id} href={`/admin/groups/${group.id}`}>
            {group.name}
          </Link>
        ),
      )}
    </nav>
  );
}
