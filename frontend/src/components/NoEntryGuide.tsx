import Link from "next/link";

import { residentMessages } from "@/lib/messages";

/**
 * 入口が分からないときの案内。
 *
 * 入口以外から開いたときと、存在しない入口を開いたときで、同じ画面を出す。
 * 違いがあると、入口の URL が正しいかどうかを推測する手がかりになる。
 * 入力欄は出さない。どのグループに登録するかは、入口でしか決められないためである。
 */
export function NoEntryGuide() {
  return (
    <main className="resident">
      <h1>ようこそ</h1>
      <p>{residentMessages.no_entry}。</p>
      <p>
        <Link className="resident-link" href="/admin/login">
          管理者の方はこちら
        </Link>
      </p>
    </main>
  );
}
