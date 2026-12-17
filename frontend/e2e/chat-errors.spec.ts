import { expect, test } from "@playwright/test";

import {
  closeScene,
  FAKE_REPLY,
  messageInput,
  mockNextSend,
  openChat,
  send,
  sendButton,
} from "./chat-helpers";

/**
 * 会話の失敗と混雑(002 の FR-019〜FR-022、spec のエッジケース)。
 *
 * 推論の失敗や混雑は、送信の応答を画面の中で差し替えて作る(`mockNextSend`)。
 */

const UNAVAILABLE = "いまお返事ができません。少し時間をおいて、もう一度話しかけてくださいね";

test("返事を作れなければ案内を出し、送った文を入力欄に戻す", async ({ browser }) => {
  const scene = await openChat(browser);
  const { page } = scene;
  await mockNextSend(page, {
    steps: [
      { event: { type: "accepted" } },
      { event: { type: "error", code: "llm_unavailable", partial: false } },
    ],
  });

  await send(page, "おなかがすきました");

  await expect(page.getByRole("status")).toHaveText(UNAVAILABLE);
  await expect(messageInput(page)).toHaveValue("おなかがすきました");
  await expect(page.locator(".chat-bubble.resident")).toHaveCount(0);
  await expect(sendButton(page)).toBeEnabled();
  await closeScene(scene);
});

test("返事が途中で止まったら、そこまでを残して案内する", async ({ browser }) => {
  const scene = await openChat(browser);
  const { page } = scene;
  await mockNextSend(page, {
    steps: [
      { event: { type: "accepted" } },
      { event: { type: "delta", text: "そうなん" } },
      { event: { type: "error", code: "llm_unavailable", partial: true } },
    ],
  });

  await send(page, "こんにちは");

  const reply = page.locator(".chat-bubble.ai").last();
  await expect(reply).toContainText("そうなん");
  await expect(reply).toContainText("(とちゅうで止まりました)");
  await expect(page.getByRole("status")).toHaveText(
    "お返事のとちゅうで止まってしまいました。もう一度話しかけてくださいね",
  );
  await expect(page.locator(".chat-bubble.resident")).toHaveText("こんにちは");
  await closeScene(scene);
});

test("無操作で会話が終わっていたら、始め直して書いた文を残す", async ({ browser }) => {
  const scene = await openChat(browser);
  const { page } = scene;
  await mockNextSend(page, { status: 409, code: "no_conversation" });

  await send(page, "ただいま");

  await expect(page.getByRole("status")).toHaveText(
    "しばらくお話がなかったので、お話を新しく始めました",
  );
  await expect(messageInput(page)).toHaveValue("ただいま");
  await expect(page.getByText(`${scene.name}さん、こんにちは。`)).toBeVisible();
  // 始め直した会話に、そのまま送れる
  await sendButton(page).click();
  await expect(page.locator(".chat-bubble.ai").last()).toHaveText(FAKE_REPLY);
  await closeScene(scene);
});

test("会話中に登録を解除されると、次の送信で入口の画面へ移る", async ({ browser }) => {
  const scene = await openChat(browser);
  const { page } = scene;
  const residents = await scene.admin.request.get(`/api/groups/${scene.group.id}/residents`);
  const [resident] = (await residents.json()) as { id: string }[];
  const removed = await scene.admin.request.delete(
    `/api/groups/${scene.group.id}/residents/${resident.id}`,
  );
  expect(removed.status()).toBe(204);

  await send(page, "こんにちは");

  await expect(page).toHaveURL(/\/e\/[^/]+$/);
  await closeScene(scene);
});

test("別のタブの返事を作っている途中なら、待ってから会話を取り直す", async ({ browser }) => {
  const scene = await openChat(browser);
  const { page } = scene;
  await mockNextSend(page, { status: 409, code: "reply_in_progress" });

  await send(page, "もしもし");

  await expect(page.getByRole("status")).toHaveText("お返事を考えています。少しお待ちくださいね");
  await expect(sendButton(page)).toBeDisabled();
  // 会話を取り直すと、待つ表示が消えて送れるようになる(US3-3)
  await expect(page.getByRole("status")).toHaveCount(0, { timeout: 10_000 });
  await expect(messageInput(page)).toHaveValue("もしもし");
  await expect(sendButton(page)).toBeEnabled();
  await closeScene(scene);
});

test("混みあっているときは待つ案内を出し、順番が来たら返事を出す", async ({ browser }) => {
  const scene = await openChat(browser);
  const { page } = scene;
  await mockNextSend(page, {
    steps: [
      { event: { type: "accepted" } },
      { event: { type: "waiting" } },
      { wait: 1500, event: { type: "delta", text: "お待たせしました" } },
      { event: { type: "done" } },
    ],
  });

  await send(page, "こんにちは");

  await expect(page.getByRole("status")).toHaveText("混みあっています。少しお待ちくださいね");
  await expect(page.locator(".chat-bubble.ai").last()).toHaveText("お待たせしました");
  await expect(page.getByRole("status")).toHaveCount(0);
  await closeScene(scene);
});

test("待っても順番が来なければ、案内を出して送った文を戻す", async ({ browser }) => {
  const scene = await openChat(browser);
  const { page } = scene;
  await mockNextSend(page, {
    steps: [
      { event: { type: "accepted" } },
      { event: { type: "waiting" } },
      { wait: 500, event: { type: "error", code: "busy", partial: false } },
    ],
  });

  await send(page, "こんにちは");

  await expect(page.getByRole("status")).toHaveText(UNAVAILABLE);
  await expect(messageInput(page)).toHaveValue("こんにちは");
  await closeScene(scene);
});
