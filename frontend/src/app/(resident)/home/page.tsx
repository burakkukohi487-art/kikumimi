import { redirect } from "next/navigation";

import { DeviceTouch } from "@/components/DeviceTouch";
import { SwitchResident } from "@/components/SwitchResident";
import { deviceDestination, getDeviceState } from "@/lib/device";

/**
 * 利用者画面。登録済みの端末で、入力なしで表示する(FR-019)。
 *
 * 会話などの機能は、後の spec でここに加える。
 */
export default async function ResidentHome() {
  const device = await getDeviceState();
  if (device.state !== "registered") {
    // 承認で登録を失った旧端末や、切り替えた後の端末は、状態に合った画面へ戻す
    redirect(deviceDestination(device));
  }

  return (
    <main className="resident">
      <DeviceTouch />
      <h1>{device.name}さん、こんにちは</h1>
      <p>この端末は、{device.name}さんが使えるようになっています。</p>
      <SwitchResident name={device.name} />
    </main>
  );
}
