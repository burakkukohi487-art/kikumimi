import { redirect } from "next/navigation";

import { WishForm } from "@/components/WishForm";
import { deviceDestination, getDeviceState } from "@/lib/device";

/**
 * 職員への要望を送る画面(005 US2)。
 *
 * `/home` と同じく、登録済みの端末でなければ端末の状態に合った画面へ移す。送信の権限は
 * API が確かめるので(FR-023)、ここでは表示の振り分けだけを行う。
 */
export default async function WishPage() {
  const device = await getDeviceState();
  if (device.state !== "registered") {
    redirect(deviceDestination(device));
  }

  return (
    <main className="resident">
      <WishForm />
    </main>
  );
}
