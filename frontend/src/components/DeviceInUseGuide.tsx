import Link from "next/link";

import { deviceDestination } from "@/lib/device";
import { adminMessage } from "@/lib/messages";
import type { DeviceState } from "@/lib/types";

/**
 * 利用者として利用中の端末で、管理者のログインや登録の画面を開いたときの案内。
 *
 * 入力欄は出さない。送っても API が拒否するので(FR-044)、先に利用者の利用を終える
 * 手順だけを伝える。利用者の画面へのリンクから、そのまま切り替えや取り下げに進める。
 */
export function DeviceInUseGuide({ device }: { device: DeviceState }) {
  return (
    <section className="admin-card" role="status">
      <p>{adminMessage("device_in_use")}。</p>
      <p>
        <Link href={deviceDestination(device)}>利用者の画面を開く</Link>
      </p>
    </section>
  );
}
