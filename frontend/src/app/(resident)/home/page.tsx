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
 * 005 で体調の記録と要望の入口を置く。入口は同じ重みのメニューとして並べ、そこから先の画面で
 * 主な操作を1つにする(005 research R10)。入口を1つにまとめると、体調を記録し終えないと
 * 要望を送れないなど、かえって遠回りになるためである。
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
    // 状態を確かめた直後に、有効期間が過ぎたか登録が解除された。開き直して振り分ける
    if (isStatus(error, 401)) {
      redirect("/home");
    }
    throw error;
  }

  return (
    <main className="resident">
      <DeviceTouch />
      <h1>{device.name}さん、こんにちは</h1>
      <nav className="resident-menu" aria-label="メニュー">
        <Link className="resident-menu-button" href="/health">
          きょうの体調
        </Link>
        <Link className="resident-menu-button" href="/wish">
          おねがい
        </Link>
      </nav>
      {home.checked_today && (
        <p className="resident-notice">{residentFormMessages.checked_today}</p>
      )}
      <p>{residentFormMessages.call_staff}</p>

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

      <SwitchResident name={device.name} />
    </main>
  );
}
