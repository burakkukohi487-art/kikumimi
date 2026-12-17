import { expect, test } from "@playwright/test";

import {
  closeScene,
  endButton,
  FAKE_REPLY,
  messageInput,
  mockNextSend,
  openChat,
  send,
  sendButton,
} from "./chat-helpers";
import { setupGroupWithResident } from "./helpers";

/**
 * AI との会話(002 の US1、FR-001〜FR-008、FR-013)。
 *
 * 試験専用の backend(compose の e2e プロファイル)は fake の推論で動く。
 */

test("利用者画面から会話を始め、あいさつがすぐ出る", async ({ browser }) => {
  const scene = await setupGroupWithResident(browser);
  const page = await scene.firstDevice.newPage();
  await page.goto("/home");

  await page.getByRole("link", { name: "おはなしする" }).click();

  await expect(page).toHaveURL(/\/chat$/);
  await expect(page.getByText(`${scene.name}さん、こんにちは。`)).toBeVisible();
  // 参考であることと、職員も見られることは常に出す(FR-008、FR-013)
  await expect(page.getByText("AI のお話は参考です。体のことは職員さんに")).toBeVisible();
  await expect(page.getByText("お話は職員さんも見られます")).toBeVisible();
  await scene.admin.close();
  await scene.firstDevice.close();
});

test("送ったメッセージと返事が表示され、再読み込みしても続きが出る", async ({ browser }) => {
  const scene = await openChat(browser);
  const { page } = scene;

  await send(page, "きょうは いい天気ですね");

  await expect(page.locator(".chat-bubble.resident")).toHaveText("きょうは いい天気ですね");
  await expect(page.locator(".chat-bubble.ai").last()).toHaveText(FAKE_REPLY);
  await expect(messageInput(page)).toHaveValue("");

  await page.reload();
  await expect(page.locator(".chat-bubble.resident")).toHaveText("きょうは いい天気ですね");
  await expect(page.locator(".chat-bubble.ai").last()).toHaveText(FAKE_REPLY);
  await closeScene(scene);
});

test("返事は「…」の後に少しずつ出て、その間は送れず終われない", async ({ browser }) => {
  const scene = await openChat(browser);
  const { page } = scene;
  await mockNextSend(page, {
    steps: [
      { event: { type: "accepted" } },
      { wait: 1500, event: { type: "delta", text: "そうなんですね。" } },
      { wait: 1500, event: { type: "delta", text: "いいですね" } },
      { event: { type: "done" } },
    ],
  });

  await send(page, "こんにちは");

  const pending = page.locator(".chat-bubble.ai").last();
  await expect(pending.getByLabel("お返事を考えています")).toHaveText("…");
  await expect(sendButton(page)).toBeDisabled();
  await expect(endButton(page)).toBeDisabled();
  // 届いた部分から表示する(FR-002)
  await expect(pending).toHaveText("そうなんですね。");
  await expect(endButton(page)).toBeDisabled();
  await expect(pending).toHaveText("そうなんですね。いいですね");
  await expect(endButton(page)).toBeEnabled();
  await closeScene(scene);
});

test("入力欄は1行から伸び、200文字を超えて入力できない", async ({ browser }) => {
  const scene = await openChat(browser);
  const { page } = scene;
  const input = messageInput(page);

  const oneLine = (await input.boundingBox())!.height;
  await input.fill("1行目\n2行目\n3行目");
  expect((await input.boundingBox())!.height).toBeGreaterThan(oneLine * 1.5);
  await input.fill("");
  expect((await input.boundingBox())!.height).toBe(oneLine);

  // 残り20文字から、残りの文字数を出す
  await input.fill("あ".repeat(179));
  await expect(page.getByText(/^あと\d+文字$/)).toHaveCount(0);
  await input.fill("あ".repeat(180));
  await expect(page.getByText("あと20文字")).toBeVisible();

  await input.fill("い".repeat(250));
  await expect(input).toHaveValue("い".repeat(200));
  await expect(page.getByText("あと0文字")).toBeVisible();
  await closeScene(scene);
});

test("空白だけでは送れない", async ({ browser }) => {
  const scene = await openChat(browser);
  const { page } = scene;

  await messageInput(page).fill("   \n  ");

  await expect(sendButton(page)).toBeDisabled();
  await closeScene(scene);
});

test("終わっていない会話があると「おはなしのつづき」になり、「おわる」ですぐ戻る", async ({
  browser,
}) => {
  const scene = await openChat(browser);
  const { page } = scene;
  await send(page, "こんにちは");
  await expect(page.locator(".chat-bubble.ai").last()).toHaveText(FAKE_REPLY);

  await page.goto("/home");
  await page.getByRole("link", { name: "おはなしのつづき" }).click();
  await expect(page.locator(".chat-bubble.resident")).toHaveText("こんにちは");

  await endButton(page).click();

  // お別れは画面に出さず、すぐに利用者画面へ戻る(FR-005)
  await expect(page).toHaveURL(/\/home$/);
  await expect(page.getByRole("link", { name: "おはなしする" })).toBeVisible();
  await closeScene(scene);
});
