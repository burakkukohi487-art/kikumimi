import { randomUUID } from "node:crypto";

import { expect, test, type BrowserContext } from "@playwright/test";

import { addMember, setupGroupWithResident } from "./helpers";

/**
 * 管理者が要望に対応する(005 US3。FR-009〜012、SC-006、SC-008)。
 *
 * 利用者の端末、オーナー、メンバーを、別々のコンテキストで表す。
 */

/** 利用者の端末から、API で要望を送る。 */
async function sendWish(device: BrowserContext, note: string): Promise<string> {
  const response = await device.request.post("/api/device/wishes", {
    data: { submission_id: randomUUID(), category: "drink", note },
  });
  expect(response.status()).toBe(201);
  return ((await response.json()) as { id: string }).id;
}

test("対応済みにすると一覧と通知と利用者の画面に反映され、未対応に戻せる", async ({ browser }) => {
  const scene = await setupGroupWithResident(browser);
  await sendWish(scene.firstDevice, "お茶がいいです");
  const devicePage = await scene.firstDevice.newPage();
  const recent = devicePage.getByRole("region", { name: "おくったおねがい" });

  const adminPage = await scene.admin.newPage();
  await adminPage.goto(`/admin/groups/${scene.group.id}/wishes`);
  const open = adminPage.getByRole("region", { name: "未対応のおねがい" });
  const done = adminPage.getByRole("region", { name: "対応済みのおねがい" });
  // 対応済みはふだん閉じておく。開いてから確かめる
  await done.getByText("対応済みのおねがい(").click();
  await expect(done.getByText("対応済みのおねがいはありません")).toBeVisible();

  await open.getByRole("button", { name: `${scene.name}さんのおねがいを対応済みにする` }).click();
  await expect(open.getByText("未対応のおねがいはありません")).toBeVisible();
  const doneRow = done.getByRole("row").filter({ hasText: scene.name });
  await expect(doneRow).toContainText("お茶がいいです");
  // 対応した管理者の名前と日時を残す(FR-010)
  await expect(doneRow).toContainText("しょくいん");
  await expect(doneRow).toContainText(/\d{1,2}\/\d{1,2} \d{2}:\d{2}.*\d{1,2}\/\d{1,2} \d{2}:\d{2}/);

  // 通知から消える
  await adminPage.goto(`/admin/groups/${scene.group.id}`);
  await expect(adminPage.getByRole("status", { name: "お知らせ" })).toHaveCount(0);

  // 利用者は開き直すと、対応されたことが分かる(SC-008)
  await devicePage.goto("/home");
  await expect(recent.getByText("職員さんが対応しました")).toBeVisible();

  // 押し間違いは未対応に戻せる
  await adminPage.goto(`/admin/groups/${scene.group.id}/wishes`);
  await done.getByText("対応済みのおねがい(").click();
  await done.getByRole("button", { name: `${scene.name}さんのおねがいを未対応に戻す` }).click();
  await expect(done.getByText("対応済みのおねがいはありません")).toBeVisible();
  await expect(open.getByRole("row").filter({ hasText: scene.name })).toHaveCount(1);
  await adminPage.goto(`/admin/groups/${scene.group.id}`);
  await expect(adminPage.getByRole("status", { name: "お知らせ" })).toContainText(
    "未対応のおねがいが 1 件あります",
  );

  await devicePage.goto("/home");
  await expect(recent.getByText("職員さんに届いています")).toBeVisible();
  await scene.admin.close();
  await scene.firstDevice.close();
});

test("ほかの管理者が先に対応していたら、そのことを伝えて一覧を取り直す", async ({ browser }) => {
  const scene = await setupGroupWithResident(browser);
  const wishId = await sendWish(scene.firstDevice, "お水がほしい");
  const member = await addMember(browser, scene.admin, scene.group.id);

  // メンバーが一覧を開いたまま、オーナーが先に対応する
  const memberPage = await member.context.newPage();
  await memberPage.goto(`/admin/groups/${scene.group.id}/wishes`);
  const open = memberPage.getByRole("region", { name: "未対応のおねがい" });
  const response = await scene.admin.request.post(
    `/api/groups/${scene.group.id}/wishes/${wishId}/done`,
  );
  expect(response.status()).toBe(200);

  await open.getByRole("button", { name: `${scene.name}さんのおねがいを対応済みにする` }).click();
  await expect(open.getByRole("alert")).toHaveText("ほかの管理者がすでに操作しました");
  // 古い表示のまま押し続けないよう、取り直して対応済みの一覧に移す
  await expect(open.getByRole("row").filter({ hasText: scene.name })).toHaveCount(0);
  const done = memberPage.getByRole("region", { name: "対応済みのおねがい" });
  await done.getByText("対応済みのおねがい(").click();
  await expect(done.getByRole("row").filter({ hasText: "お水がほしい" })).toHaveCount(1);

  await member.context.close();
  await scene.admin.close();
  await scene.firstDevice.close();
});

test("一覧は折りたためて、操作して取り直しても開閉の状態は変わらない", async ({ browser }) => {
  const scene = await setupGroupWithResident(browser);
  await sendWish(scene.firstDevice, "1つめ");
  await sendWish(scene.firstDevice, "2つめ");

  const adminPage = await scene.admin.newPage();
  await adminPage.goto(`/admin/groups/${scene.group.id}/wishes`);
  const open = adminPage.getByRole("region", { name: "未対応のおねがい" });
  const done = adminPage.getByRole("region", { name: "対応済みのおねがい" });
  const openRows = open.getByRole("row").filter({ hasText: scene.name });
  const doneRows = done.getByRole("row").filter({ hasText: scene.name });

  // 最初は、未対応を開き、たまっていく対応済みを閉じておく。見出しには件数を出す
  await expect(open.getByText("未対応のおねがい(2件)")).toBeVisible();
  await expect(done.getByText("対応済みのおねがい(0件)")).toBeVisible();
  await expect(openRows).toHaveCount(2);
  await expect(done.getByText("対応済みのおねがいはありません")).toBeHidden();

  // 対応済みを開いたまま操作して画面が取り直されても、開いた状態のまま
  await done.getByText("対応済みのおねがい(").click();
  await openRows
    .first()
    .getByRole("button", { name: `${scene.name}さんのおねがいを対応済みにする` })
    .click();
  await expect(done.getByText("対応済みのおねがい(1件)")).toBeVisible();
  await expect(doneRows).toHaveCount(1);

  // 未対応を閉じても、閉じたまま
  await open.getByText("未対応のおねがい(").click();
  await expect(openRows).toHaveCount(0);
  await doneRows.getByRole("button", { name: `${scene.name}さんのおねがいを未対応に戻す` }).click();
  await expect(open.getByText("未対応のおねがい(2件)")).toBeVisible();
  await expect(openRows).toHaveCount(0);

  await scene.admin.close();
  await scene.firstDevice.close();
});