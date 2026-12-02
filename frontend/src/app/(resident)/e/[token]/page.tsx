import Link from "next/link";
import { redirect } from "next/navigation";

import { NoEntryGuide } from "@/components/NoEntryGuide";
import { ResidentEntryForm } from "@/components/ResidentEntryForm";
import { isAdminLoggedIn } from "@/lib/auth";
import { deviceDestination, getDeviceState } from "@/lib/device";
import { residentMessages } from "@/lib/messages";
import { isStatus, serverGet } from "@/lib/server-api";

/**
 * 利用者の入口。ユーザー名とコードを入力して利用を始める。
 *
 * グループ名は出さない(FR-040)。入口の URL を知っただけの人に、どの施設のものかを
 * 知らせないためである。
 */
export default async function ResidentEntryPage({
  params,
  searchParams,
}: PageProps<"/e/[token]">) {
  const { token } = await params;
  // 展示用のコード入りの入口(FR-042)。コードは入力済みにするだけで、ここでは照合しない
  const { code } = await searchParams;
  const initialCode = typeof code === "string" ? code : undefined;

  const device = await getDeviceState();
  // 使用中の端末では入力させない。送信しても device_busy になるだけである
  if (device.state === "registered" || device.state === "pending") {
    redirect(deviceDestination(device));
  }

  if (!(await isResidentEntry(token))) {
    return <NoEntryGuide />;
  }

  if (await isAdminLoggedIn()) {
    // 職員がログインしたまま端末を渡すと、利用者が管理画面を開けてしまう。入力させず、
    // 先にログアウトするよう案内する(FR-044、R19)。送っても API が拒否する
    return (
      <main className="resident">
        <h1>はじめる前に</h1>
        <p className="resident-notice" role="status">
          {residentMessages.admin_logged_in}。
        </p>
        <p>
          <Link className="resident-link" href="/admin">
            管理画面を開く
          </Link>
        </p>
      </main>
    );
  }

  // 端末の却下は、最後に使った入口についてのものである。別のグループの入口では却下されて
  // いないので、案内を出さない
  const rejectedHere = device.state === "rejected" && device.entry_token === token;

  return (
    <main className="resident">
      <h1>はじめましょう</h1>
      {rejectedHere ? (
        // 却下の案内。開き直しても、別の名前を送信するまで出し続ける(FR-028)。
        // 既存の利用者の情報は出さない(FR-030)
        <p className="resident-notice" role="status">
          {residentMessages.rejected}。
        </p>
      ) : (
        <p>おなまえと、職員さんに教えてもらったコードを入れてください。</p>
      )}
      <ResidentEntryForm token={token} initialCode={initialCode} />
    </main>
  );
}

/** 利用者用の入口として存在するか確かめる。管理者用の入口も、ないものとして扱う。 */
async function isResidentEntry(token: string): Promise<boolean> {
  try {
    const entry = await serverGet<{ kind: string }>(`/api/entries/${encodeURIComponent(token)}`);
    return entry.kind === "resident";
  } catch (error) {
    if (isStatus(error, 404)) {
      return false;
    }
    throw error;
  }
}
