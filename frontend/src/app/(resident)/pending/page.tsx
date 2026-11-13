import { redirect } from "next/navigation";

import { PendingWatcher } from "@/components/PendingWatcher";
import { deviceDestination, getDeviceState } from "@/lib/device";
import { residentMessages } from "@/lib/messages";

/**
 * 確認待ちの画面。登録済みの名前を入力した端末に、職員の確認を待つよう案内する。
 *
 * 既存の利用者の情報は一切出さない(FR-030)。入力した人が別人かもしれないためである。
 */
export default async function PendingPage() {
  const device = await getDeviceState();
  if (device.state !== "pending") {
    // 承認、却下、取り下げの後や、確認待ちでない端末が開いたときは、状態に合った画面へ進む
    redirect(deviceDestination(device));
  }

  return (
    <main className="resident">
      <h1>少しお待ちください</h1>
      <p role="status">{residentMessages.pending}。</p>
      <PendingWatcher />
    </main>
  );
}
