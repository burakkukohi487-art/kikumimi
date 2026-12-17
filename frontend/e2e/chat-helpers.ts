import { expect, type Browser, type BrowserContext, type Page } from "@playwright/test";

import { setupGroupWithResident, type Group } from "./helpers";

/**
 * 会話の画面の試験の補助関数(specs/002-ai-chat)。
 *
 * 試験専用の backend(compose の e2e プロファイル)は `LLM_BACKEND=fake` に固定してある。
 * fake は決まった返事を1文字ずつ返す。
 */

/** fake の返事(backend/app/chat/llm.py の FakeChatModel)。 */
export const FAKE_REPLY = "そうなんですね。もう少し聞かせてくださいね";

export type ChatScene = {
  admin: BrowserContext;
  device: BrowserContext;
  page: Page;
  group: Group;
  name: string;
};

/**
 * 登録済みの利用者の端末で、会話の画面を開く。あいさつが出るまで待つ。
 *
 * 管理者と端末のコンテキストは、`closeScene` で閉じる。
 */
export async function openChat(browser: Browser): Promise<ChatScene> {
  const scene = await setupGroupWithResident(browser);
  const page = await scene.firstDevice.newPage();
  await page.goto("/chat");
  await expect(page.getByText(`${scene.name}さん、こんにちは。`)).toBeVisible();
  return {
    admin: scene.admin,
    device: scene.firstDevice,
    page,
    group: scene.group,
    name: scene.name,
  };
}

/** `openChat` で作った管理者と端末のコンテキストを閉じる。 */
export async function closeScene(scene: ChatScene): Promise<void> {
  await scene.admin.close();
  await scene.device.close();
}

/** 会話の画面の入力欄。 */
export function messageInput(page: Page) {
  return page.getByRole("textbox", { name: "お話しすること" });
}

/** 会話の画面の「おくる」。 */
export function sendButton(page: Page) {
  return page.getByRole("button", { name: "おくる" });
}

/** 会話の画面の「おわる」。 */
export function endButton(page: Page) {
  return page.getByRole("button", { name: "おわる" });
}

/** メッセージを書いて送る。 */
export async function send(page: Page, text: string): Promise<void> {
  await messageInput(page).fill(text);
  await sendButton(page).click();
}

/** 返事のストリームの1行と、その行を出すまでに待つ時間。 */
export type StreamStep = { wait?: number; event: Record<string, unknown> };

export type MockedSend =
  | { status: number; code: string }
  | { steps: StreamStep[] };

/**
 * 次の1回の送信の応答を、ページの中で差し替える。
 *
 * `page.route` は応答の本文をまとめて返すので、イベントが少しずつ届く様子を作れない。
 * そこで画面の `fetch` を1回だけ差し替え、時間をおいて1行ずつ流す。
 * 再読み込みや画面の移動で差し替えは消える。
 */
export async function mockNextSend(page: Page, mocked: MockedSend): Promise<void> {
  await page.evaluate((spec) => {
    const original = window.fetch;
    window.fetch = async (input, init) => {
      const url = typeof input === "string" ? input : input instanceof URL ? input.href : input.url;
      if (!url.endsWith("/api/chat/conversation/messages")) {
        return original(input, init);
      }
      window.fetch = original;
      if ("status" in spec) {
        return new Response(JSON.stringify({ error: { code: spec.code } }), {
          status: spec.status,
          headers: { "Content-Type": "application/json" },
        });
      }
      const encoder = new TextEncoder();
      const body = new ReadableStream<Uint8Array>({
        async start(controller) {
          for (const step of spec.steps) {
            await new Promise((resolve) => setTimeout(resolve, step.wait ?? 0));
            controller.enqueue(encoder.encode(`${JSON.stringify(step.event)}\n`));
          }
          controller.close();
        },
      });
      return new Response(body, {
        status: 200,
        headers: { "Content-Type": "application/x-ndjson" },
      });
    };
  }, mocked);
}
