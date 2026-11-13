import { redirect } from "next/navigation";

import { NoEntryGuide } from "@/components/NoEntryGuide";
import { deviceDestination, getDeviceState } from "@/lib/device";

/**
 * 利用者向けのトップ。
 *
 * 登録済みの端末は、入力なしで利用者画面へ進める(FR-019)。端末の記憶がなければ、
 * 職員に入口を確かめるよう案内する。
 */
export default async function ResidentTop() {
  const device = await getDeviceState();
  if (device.state !== "none") {
    redirect(deviceDestination(device));
  }
  return <NoEntryGuide />;
}
