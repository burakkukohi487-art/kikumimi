import { redirect } from "next/navigation";

import { NoEntryGuide } from "@/components/NoEntryGuide";
import { ResidentEntryForm } from "@/components/ResidentEntryForm";
import { deviceDestination, getDeviceState } from "@/lib/device";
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

  return (
    <main className="resident">
      <h1>はじめましょう</h1>
      <p>おなまえと、職員さんに教えてもらったコードを入れてください。</p>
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
