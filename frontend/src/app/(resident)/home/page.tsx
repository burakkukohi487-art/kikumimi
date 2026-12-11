import Link from "next/link";
import { redirect } from "next/navigation";

import { DeviceTouch } from "@/components/DeviceTouch";
import { SwitchResident } from "@/components/SwitchResident";
import { deviceDestination, getDeviceState } from "@/lib/device";
import { residentFormMessages, wishCategoryLabels, wishStatusLabels } from "@/lib/messages";
import { isStatus, serverGet } from "@/lib/server-api";
import type { DeviceHome } from "@/lib/types";

/**
 * 利用者画面。登録済みの端末で、入力なしで表示する(FR-019)。
 *
 * 体調の記録と要望の入口を大きなボタンで並べるメニューにする(005 research R10)。
 * 入口を1つにまとめると、体調を記録し終えないと要望を送れないなど遠回りになるためである。
 */
export default async function ResidentHome() {
  const device = await getDeviceState();
  if (device.state !== "registered") {
    // 承認で登録を失った旧端末や、切り替えた後の端末は、状態に合った画面へ戻す
    redirect(deviceDestination(device));
  }

  let home: DeviceHome;
  try {
    home = await serverGet<DeviceHome>("/api/device/home");
  } catch (error) {
    if (isStatus(error, 401)) {
      // 状態を確かめた直後に有効期間が過ぎたか、登録が解除された
      redirect("/");
    }
    throw error;
  }

  return (
    <main className="resident">
      <DeviceTouch />
      <h1>{device.name}さん、こんにちは</h1>
      <nav className="resident-menu" aria-label="メニュー">
        <Link className="resident-menu-item" href="/wish">
          おねがい
        </Link>
      </nav>
      <p className="resident-notice">{residentFormMessages.call_staff}</p>

      {home.wishes.length > 0 && (
        <section className="resident-section" aria-labelledby="recent-wishes">
          <h2 id="recent-wishes">おくったおねがい</h2>
          <ul className="resident-wishes">
            {home.wishes.map((wish) => (
              <li key={wish.id}>
                <span className="resident-wish-category">{wishCategoryLabels[wish.category]}</span>
                {wish.note && <span>{wish.note}</span>}
                <span className={`resident-wish-status ${wish.status}`}>
                  {wishStatusLabels[wish.status]}
                </span>
              </li>
            ))}
          </ul>
        </section>
      )}

      <p>この端末は、{device.name}さんが使えるようになっています。</p>
      <SwitchResident name={device.name} />
    </main>
  );
}
