import { redirect } from "next/navigation";

import { ChatView } from "@/components/ChatView";
import { DeviceTouch } from "@/components/DeviceTouch";
import { deviceDestination, getDeviceState } from "@/lib/device";
import { isStatus, serverGet } from "@/lib/server-api";
import type { Conversation } from "@/lib/types";

/**
 * AI との会話の画面(specs/002-ai-chat/contracts/screens.md の `/chat`)。
 *
 * 登録済みの端末だけが開ける。終わっていない会話があれば、その続きを表示する(FR-007)。
 * なければ、画面を開いた時点で会話を始める。
 */
export default async function ChatPage() {
  const device = await getDeviceState();
  if (device.state !== "registered") {
    redirect(deviceDestination(device));
  }

  let conversation: Conversation | null;
  try {
    ({ conversation } = await serverGet<{ conversation: Conversation | null }>(
      "/api/chat/conversation",
    ));
  } catch (error) {
    if (isStatus(error, 401)) {
      // 端末の状態を取った直後に、有効期間が過ぎたか登録が外れた
      redirect("/");
    }
    throw error;
  }

  return (
    <main className="resident chat">
      <DeviceTouch />
      <ChatView initial={conversation} />
    </main>
  );
}
