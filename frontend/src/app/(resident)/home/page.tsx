import Link from "next/link";
import { redirect } from "next/navigation";

import { DeviceTouch } from "@/components/DeviceTouch";
import { SwitchResident } from "@/components/SwitchResident";
import { deviceDestination, getDeviceState } from "@/lib/device";
import { serverGet } from "@/lib/server-api";
import type { Conversation } from "@/lib/types";

/**
 * 利用者画面。登録済みの端末で、入力なしで表示する(FR-019)。
 *
 * 主な操作は、AI との会話を始める「おはなしする」(002)。
 */
export default async function ResidentHome() {
  const device = await getDeviceState();
  if (device.state !== "registered") {
    // 承認で登録を失った旧端末や、切り替えた後の端末は、状態に合った画面へ戻す
    redirect(deviceDestination(device));
  }

  // 終わっていない会話があれば、続きから話せることが分かる文言にする(contracts/screens.md)
  let continuing = false;
  try {
    const { conversation } = await serverGet<{ conversation: Conversation | null }>(
      "/api/chat/conversation",
    );
    continuing = conversation !== null;
  } catch {
    // 取れなくても会話の画面は開けるので、利用者画面の表示は止めない
  }

  return (
    <main className="resident">
      <DeviceTouch />
      <h1>{device.name}さん、こんにちは</h1>
      <SwitchResident name={device.name}>
        <Link className="resident-primary resident-primary-link" href="/chat">
          {continuing ? "おはなしのつづき" : "おはなしする"}
        </Link>
        <p>この端末は、{device.name}さんが使えるようになっています。</p>
      </SwitchResident>
    </main>
  );
}
