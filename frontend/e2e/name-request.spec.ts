import { expect, test, type Page } from "@playwright/test";

import {
  decideNameRequests,
  newContext,
  pathOf,
  setupGroup,
  setupGroupWithResident,
  startResident,
  uniqueName,
} from "./helpers";

/**
 * 同名の登録の確認と承認(US5)。
 *
 * 登録済みの利用者の端末、同じ名前を入力した端末、管理者を、別々のコンテキストで表す。
 * 試験の `page` は、同じ名前を入力する端末である。
 */

const PENDING = "職員さんが確認しています。少しお待ちください";
const REJECTED = "同じお名前の方がいらっしゃるようです。フルネームやあだ名で教えてください";

// 確認待ちの画面は5秒ごとに状態を取得し直すので、切り替わりを余裕をもって待つ
const AUTO_UPDATE = { timeout: 15_000 };

async function enter(page: Page, entryPath: string, name: string, code: string): Promise<void> {
  await page.goto(entryPath);
  await page.getByLabel("おなまえ").fill(name);
  await page.getByLabel("コード").fill(code);
  await page.getByRole("button", { name: "はじめる" }).click();
}

test("登録済みの名前を入力すると確認待ちになり、承認されると自動で利用者画面になる", async ({
  page,
  browser,
}) => {
  const scene = await setupGroupWithResident(browser);

  await enter(page, scene.entryPath, scene.name, scene.code);
  await expect(page).toHaveURL(/\/pending$/);
  await expect(page.getByText(PENDING)).toBeVisible();
  // 確認待ちの間は、入力欄も、既存の利用者の情報も出さない(FR-030)
  await expect(page.getByRole("textbox")).toHaveCount(0);
  await expect(page.getByText(scene.name)).toHaveCount(0);

  // 管理者の画面に通知が出て、申請の画面で承認できる
  const adminPage = await scene.admin.newPage();
  await adminPage.goto(`/admin/groups/${scene.group.id}`);
  const notice = adminPage.getByRole("status", { name: "お知らせ" });
  await expect(notice).toContainText("登録済みの名前での利用の申請が 1 件あります");
  await notice.getByRole("link", { name: "申請を確認する" }).click();
  const requests = adminPage.getByRole("region", { name: "登録済みの名前での利用の申請" });
  await expect(requests.getByRole("cell", { name: scene.name, exact: true })).toBeVisible();
  // 申請があるときは、承認と却下の意味を説明する
  await expect(requests.getByText("別の端末から入力されました")).toBeVisible();
  await requests.getByRole("button", { name: `${scene.name}さんの申請を承認する` }).click();
  await expect(requests.getByText("未処理の申請はありません")).toBeVisible();
  // 申請がなくなったら、「入力されました」という説明も消える(実際と食い違わないように)
  await expect(requests.getByText("別の端末から入力されました")).toHaveCount(0);

  // 申請した端末は、何も操作しなくても利用者画面へ進む
  await expect(page).toHaveURL(/\/home$/, AUTO_UPDATE);
  await expect(page.getByRole("heading", { name: new RegExp(scene.name) })).toBeVisible();

  // それまでの端末は登録を失い、開き直すと入力画面になる(SC-010)
  const oldPage = await scene.firstDevice.newPage();
  for (const path of ["/", "/home"]) {
    await oldPage.goto(path);
    await expect(oldPage).toHaveURL(new RegExp(`${scene.entryPath}$`));
    await expect(oldPage.getByLabel("おなまえ")).toBeVisible();
    await expect(oldPage.getByText(scene.name)).toHaveCount(0);
  }

  // 利用者は増えていない
  await adminPage.goto(`/admin/groups/${scene.group.id}`);
  await expect(adminPage.getByRole("cell", { name: scene.name, exact: true })).toHaveCount(1);
  await expect(adminPage.getByRole("status", { name: "お知らせ" })).toHaveCount(0);
  await scene.admin.close();
  await scene.firstDevice.close();
});

test("却下されると、見分けのつく名前の入力を案内し、別の名前で始められる", async ({
  page,
  browser,
}) => {
  const scene = await setupGroupWithResident(browser);
  await enter(page, scene.entryPath, scene.name, scene.code);
  await expect(page).toHaveURL(/\/pending$/);

  expect(await decideNameRequests(scene.admin, scene.group.id, "reject")).toBe(1);

  // 何も操作しなくても、入力画面に戻って案内が出る
  await expect(page).toHaveURL(new RegExp(`${scene.entryPath}$`), AUTO_UPDATE);
  await expect(page.getByText(REJECTED)).toBeVisible();
  await expect(page.getByText(scene.name)).toHaveCount(0);

  // 開き直しても、案内は消えない
  await page.reload();
  await expect(page.getByText(REJECTED)).toBeVisible();
  await page.goto("/");
  await expect(page).toHaveURL(new RegExp(`${scene.entryPath}$`));
  await expect(page.getByText(REJECTED)).toBeVisible();

  // 別の名前を送っても、コードを間違えて始められなかったときは、案内を消さない(FR-028)
  await page.getByLabel("おなまえ").fill(uniqueName("はなこ"));
  await page.getByLabel("コード").fill("zzzzzz");
  await page.getByRole("button", { name: "はじめる" }).click();
  await expect(page.locator("main").getByRole("alert")).toHaveText(
    "コードをもう一度確かめてみましょう",
  );
  await page.reload();
  await expect(page.getByText(REJECTED)).toBeVisible();

  // 別の名前では、確認なしで始められる
  const another = uniqueName("はなこ");
  await page.getByLabel("おなまえ").fill(another);
  await page.getByLabel("コード").fill(scene.code);
  await page.getByRole("button", { name: "はじめる" }).click();
  await expect(page).toHaveURL(/\/home$/);
  await expect(page.getByRole("heading", { name: new RegExp(another) })).toBeVisible();

  // 元の利用者の端末は、そのまま使える
  const oldPage = await scene.firstDevice.newPage();
  await oldPage.goto("/");
  await expect(oldPage).toHaveURL(/\/home$/);
  await expect(oldPage.getByRole("heading", { name: new RegExp(scene.name) })).toBeVisible();

  // 案内は役目を終えたので、切り替えて入力画面に戻っても出ない
  await page.getByRole("button", { name: "利用者を切り替える" }).click();
  await page.getByRole("button", { name: "切り替える", exact: true }).click();
  await expect(page).toHaveURL(new RegExp(`${scene.entryPath}$`));
  await expect(page.getByLabel("おなまえ")).toBeVisible();
  await expect(page.getByText(REJECTED)).toHaveCount(0);
  await scene.admin.close();
  await scene.firstDevice.close();
});

test("別の管理者が先に処理した申請を押すと、すでに処理されたことを伝える", async ({
  page,
  browser,
}) => {
  const scene = await setupGroupWithResident(browser);
  await enter(page, scene.entryPath, scene.name, scene.code);
  await expect(page).toHaveURL(/\/pending$/);

  const adminPage = await scene.admin.newPage();
  await adminPage.goto(`/admin/groups/${scene.group.id}/requests`);
  const requests = adminPage.getByRole("region", { name: "登録済みの名前での利用の申請" });
  await expect(requests.getByRole("cell", { name: scene.name, exact: true })).toBeVisible();

  // 画面を開いている間に、別の管理者が先に却下する
  expect(await decideNameRequests(scene.admin, scene.group.id, "reject")).toBe(1);
  await requests.getByRole("button", { name: `${scene.name}さんの申請を承認する` }).click();

  // 行が黙って消えるのではなく、理由が読める。一瞬出て消えるのでは読めないので、
  // 画面の通信が落ち着いた後も残っていることを確かめる
  await expect(requests.getByRole("button", { name: /申請を承認する/ })).toHaveCount(0);
  await adminPage.waitForLoadState("networkidle");
  await expect(requests.getByRole("alert")).toHaveText("この申請はすでに処理されています");
  await scene.admin.close();
  await scene.firstDevice.close();
});

test("却下の案内は、却下されたグループの入口だけに出す", async ({ page, browser }) => {
  const scene = await setupGroupWithResident(browser);
  await enter(page, scene.entryPath, scene.name, scene.code);
  await expect(page).toHaveURL(/\/pending$/);
  expect(await decideNameRequests(scene.admin, scene.group.id, "reject")).toBe(1);
  await expect(page).toHaveURL(new RegExp(`${scene.entryPath}$`), AUTO_UPDATE);
  await expect(page.getByText(REJECTED)).toBeVisible();

  // 別のグループの入口では、却下されていないので案内を出さない
  const other = await newContext(browser);
  const { entries } = await setupGroup(other);
  await page.goto(pathOf(entries.resident.url));
  await expect(page.getByLabel("おなまえ")).toBeVisible();
  await expect(page.getByText(REJECTED)).toHaveCount(0);

  // 元のグループの入口に戻ると、案内はまだ出る
  await page.goto(scene.entryPath);
  await expect(page.getByText(REJECTED)).toBeVisible();
  await other.close();
  await scene.admin.close();
  await scene.firstDevice.close();
});

test("確認待ちを取り下げると、入力画面に戻り、申請は一覧から消える", async ({ page, browser }) => {
  const scene = await setupGroupWithResident(browser);
  await enter(page, scene.entryPath, scene.name, scene.code);
  await expect(page).toHaveURL(/\/pending$/);

  await page.getByRole("button", { name: "ちがう名前で入れなおす" }).click();
  await expect(page).toHaveURL(new RegExp(`${scene.entryPath}$`));
  await expect(page.getByLabel("おなまえ")).toHaveValue("");
  // 取り下げは却下ではないので、却下の案内は出さない
  await expect(page.getByText(REJECTED)).toHaveCount(0);

  const adminPage = await scene.admin.newPage();
  await adminPage.goto(`/admin/groups/${scene.group.id}/requests`);
  await expect(
    adminPage
      .getByRole("region", { name: "登録済みの名前での利用の申請" })
      .getByText("未処理の申請はありません"),
  ).toBeVisible();
  await scene.admin.close();
  await scene.firstDevice.close();
});

test("確認待ちの端末は、どこから開き直しても確認待ちの画面になる", async ({
  page,
  context,
  browser,
}) => {
  const scene = await setupGroupWithResident(browser);
  expect(await startResident(context, scene.entryPath, scene.name, scene.code)).toBe(202);

  for (const path of ["/", "/home", scene.entryPath, "/pending"]) {
    await page.goto(path);
    await expect(page).toHaveURL(/\/pending$/);
    await expect(page.getByText(PENDING)).toBeVisible();
  }
  await scene.admin.close();
  await scene.firstDevice.close();
});

test("確認待ちでない端末が確認待ちの画面を開くと、状態に合った画面へ進む", async ({
  page,
  context,
  browser,
}) => {
  // 端末の記憶がなければ、入口の案内
  await page.goto("/pending");
  await expect(page).toHaveURL(/\/$/);
  await expect(page.getByText("職員さんに入口を教えてもらいましょう")).toBeVisible();

  // 登録済みなら、利用者画面
  const scene = await setupGroupWithResident(browser);
  const name = uniqueName("はなこ");
  expect(await startResident(context, scene.entryPath, name, scene.code)).toBe(201);
  await page.goto("/pending");
  await expect(page).toHaveURL(/\/home$/);
  await scene.admin.close();
  await scene.firstDevice.close();
});
