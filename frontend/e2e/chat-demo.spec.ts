import { expect, test } from "@playwright/test";

import { closeScene, FAKE_REPLY, openChat, send } from "./chat-helpers";

/**
 * 展示デモの通し(002 の SC-009)。
 *
 * 会話の開始、3往復の会話、会話の終了、管理画面での会話の確認を続けて行う。
 * `npx playwright test e2e/chat-demo.spec.ts --repeat-each=5` で続けて通ることを確かめる。
 */

const SAYINGS = ["きょうは いい天気ですね", "朝ごはんは おかゆでした", "孫が あそびに来ます"];

test("会話を始めて3往復し、終えた会話を管理画面で確かめる", async ({ browser }) => {
  const scene = await openChat(browser);
  const { page } = scene;

  for (const [index, saying] of SAYINGS.entries()) {
    await send(page, saying);
    // あいさつと、それまでの返事の後に、今回の返事が出る
    await expect(page.locator(".chat-bubble.ai")).toHaveCount(index + 2);
    await expect(page.locator(".chat-bubble.ai").last()).toHaveText(FAKE_REPLY);
  }
  await page.getByRole("button", { name: "おわる" }).click();
  await expect(page).toHaveURL(/\/home$/);

  const admin = await scene.admin.newPage();
  await admin.goto(`/admin/groups/${scene.group.id}`);
  await admin.getByRole("link", { name: scene.name }).click();
  const row = admin.getByRole("row").nth(1);
  // 開始日時、往復数、終わり方の順
  await expect(row.getByRole("cell").nth(1)).toHaveText("3");
  await expect(row.getByRole("cell").nth(2)).toHaveText("おわる");
  await row.getByRole("link").click();

  const messages = admin.locator(".admin-message");
  // あいさつ、3往復、お別れ
  await expect(messages).toHaveCount(8);
  for (const [index, saying] of SAYINGS.entries()) {
    await expect(messages.nth(1 + index * 2)).toContainText(saying);
    await expect(messages.nth(2 + index * 2)).toContainText(FAKE_REPLY);
  }
  await closeScene(scene);
});
