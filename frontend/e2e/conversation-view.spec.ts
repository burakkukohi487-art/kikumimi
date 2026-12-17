import { expect, test } from "@playwright/test";

import { closeScene, FAKE_REPLY, openChat, send } from "./chat-helpers";
import { newContext, setupGroup, setupGroupWithResident } from "./helpers";

/**
 * 管理者による会話の閲覧(002 の US4、FR-026、FR-029)。
 *
 * 「しばらく操作なし」と「(途中で止まりました)」は、10分の無操作や推論の失敗を画面の試験で
 * 作れないので、backend の試験(test_conversation_view.py)で確かめる。
 */

test("会話がなければ「まだ会話はありません」と出る", async ({ browser }) => {
  // 会話の画面を開くと会話が始まるので、登録しただけの利用者で確かめる
  const scene = await setupGroupWithResident(browser);
  const admin = await scene.admin.newPage();

  await admin.goto(`/admin/groups/${scene.group.id}`);
  await admin.getByRole("link", { name: scene.name }).click();

  await expect(admin.getByRole("heading", { name: `${scene.name}さんの会話` })).toBeVisible();
  await expect(admin.getByText("まだ会話はありません。")).toBeVisible();
  await scene.admin.close();
  await scene.firstDevice.close();
});

test("利用者を開くと会話の一覧が出て、会話を開くと全文が出る", async ({ browser }) => {
  const scene = await openChat(browser);
  const { page } = scene;
  await send(page, "ひとつめ");
  await expect(page.locator(".chat-bubble.ai").last()).toHaveText(FAKE_REPLY);
  await page.getByRole("button", { name: "おわる" }).click();
  await expect(page).toHaveURL(/\/home$/);
  await page.getByRole("link", { name: "おはなしする" }).click();
  await send(page, "ふたつめ");
  await expect(page.locator(".chat-bubble.ai").last()).toHaveText(FAKE_REPLY);

  const admin = await scene.admin.newPage();
  await admin.goto(`/admin/groups/${scene.group.id}`);
  await admin.getByRole("link", { name: scene.name }).click();

  const rows = admin.getByRole("row");
  // 見出しの行と、新しい順に会話中、終わった会話
  await expect(rows).toHaveCount(3);
  // 開始日時、往復数、終わり方の順
  await expect(rows.nth(1).getByRole("cell").nth(1)).toHaveText("1");
  await expect(rows.nth(1).getByRole("cell").nth(2)).toHaveText("会話中");
  await expect(rows.nth(2).getByRole("cell").nth(1)).toHaveText("1");
  await expect(rows.nth(2).getByRole("cell").nth(2)).toHaveText("おわる");

  await rows.nth(2).getByRole("link").click();
  const messages = admin.locator(".admin-message");
  await expect(messages).toHaveCount(4);
  await expect(messages.nth(0)).toContainText(`AI・`);
  await expect(messages.nth(0)).toContainText(`${scene.name}さん、こんにちは。`);
  await expect(messages.nth(1)).toContainText("利用者・");
  await expect(messages.nth(1)).toContainText("ひとつめ");
  await expect(messages.nth(2)).toContainText(FAKE_REPLY);
  // お別れは利用者の画面には出さないが、記録には残る
  await expect(messages.nth(3)).toContainText("お話しできてうれしかったです");
  await expect(admin.getByText("会話中です。最新の内容は開き直すと表示されます")).toHaveCount(0);

  await admin.getByRole("link", { name: "会話の一覧に戻る" }).click();
  await rows.nth(1).getByRole("link").click();
  await expect(admin.getByText("会話中です。最新の内容は開き直すと表示されます")).toBeVisible();
  await expect(admin.locator(".admin-message").nth(1)).toContainText("ふたつめ");
  await closeScene(scene);
});

test("他のグループの利用者と会話の URL を直接開くと 404 になる", async ({ browser }) => {
  const scene = await openChat(browser);
  await send(scene.page, "こんにちは");
  await expect(scene.page.locator(".chat-bubble.ai").last()).toHaveText(FAKE_REPLY);
  const residents = await scene.admin.request.get(`/api/groups/${scene.group.id}/residents`);
  const [resident] = (await residents.json()) as { id: string }[];
  const list = await scene.admin.request.get(
    `/api/groups/${scene.group.id}/residents/${resident.id}/conversations`,
  );
  const [conversation] = ((await list.json()) as { conversations: { id: string }[] })
    .conversations;

  const outsider = await newContext(browser);
  const { group: otherGroup } = await setupGroup(outsider);
  const page = await outsider.newPage();
  const paths = [
    `/admin/groups/${scene.group.id}/residents/${resident.id}`,
    `/admin/groups/${scene.group.id}/residents/${resident.id}/conversations/${conversation.id}`,
    `/admin/groups/${otherGroup.id}/residents/${resident.id}`,
    `/admin/groups/${otherGroup.id}/residents/${resident.id}/conversations/${conversation.id}`,
  ];
  for (const path of paths) {
    const response = await page.goto(path);
    expect(response?.status(), path).toBe(404);
  }
  await outsider.close();
  await closeScene(scene);
});
