import { redirect } from "next/navigation";

import { DeviceTouch } from "@/components/DeviceTouch";
import { HealthCheckForm } from "@/components/HealthCheckForm";
import { deviceDestination, getDeviceState } from "@/lib/device";
import { isStatus, serverGet } from "@/lib/server-api";
import type { DeviceHealthQuestions } from "@/lib/types";

/**
 * 今日の体調の記録(005 US1)。
 *
 * 質問はここで1回だけ取得し、送るまで同じ質問を使う。答えている途中で管理者が質問を
 * 変えても、画面が変わらないようにするためである(spec の Edge Cases)。
 */
export default async function HealthPage() {
  const device = await getDeviceState();
  if (device.state !== "registered") {
    redirect(deviceDestination(device));
  }

  let questions: DeviceHealthQuestions;
  try {
    questions = await serverGet<DeviceHealthQuestions>("/api/device/health-questions");
  } catch (error) {
    // 状態を確かめた直後に、有効期間が過ぎたか登録が解除された。/home が振り分け直す
    if (isStatus(error, 401)) {
      redirect("/home");
    }
    throw error;
  }

  return (
    <main className="resident">
      <DeviceTouch />
      <HealthCheckForm questions={questions} />
    </main>
  );
}
