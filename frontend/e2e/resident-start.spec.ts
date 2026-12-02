import { expect, test, type Browser, type Page } from "@playwright/test";

import { newContext, pathOf, setupGroup, startResident, tokenOf, uniqueName } from "./helpers";

/** 利用者の利用開始と端末の記憶(US2)。 */

const NO_ENTRY = "はじめるには、職員さんに入口を教えてもらいましょう";

type Entry = { path: string; code: string; adminPath: string };

/** 管理者(別のコンテキスト)がグループを作り、利用者用の入口とコードを用意する。 */
async function prepareEntry(browser: Browser): Promise<Entry> {
  const admin = await newContext(browser);
  const { entries } = await setupGroup(admin);
  await admin.close();
  return {
    path: pathOf(entries.resident.url),
    code: entries.resident.code!,
    // 管理者用の入口のトークンを、利用者用のパスに入れたもの(種別の違う入口)
    adminPath: `/e/${tokenOf(entries.admin!.url)}`,
  };
}

async function fillAndStart(page: Page, name: string, code: string): Promise<void> {
  await page.getByLabel("おなまえ").fill(name);
  await page.getByLabel("コード").fill(code);
  await page.getByRole("button", { name: "はじめる" }).click();
}

test("入口で名前とコードを入れると、1分以内に始められる", async ({ page, browser }) => {
  const entry = await prepareEntry(browser);
  const name = uniqueName();

  const startedAt = Date.now();
  await page.goto(entry.path);
  await fillAndStart(page, name, entry.code);

  await expect(page).toHaveURL(/\/home$/);
  await expect(page.getByRole("heading", { name: new RegExp(name) })).toBeVisible();
  // SC-002。自動操作なので実際の人より速いが、画面の遷移が遅くないことを確かめる
  expect(Date.now() - startedAt).toBeLessThan(60_000);
});

test("大文字や前後の空白が混ざったコードでも始められる", async ({ page, browser }) => {
  const entry = await prepareEntry(browser);
  await page.goto(entry.path);
  await fillAndStart(page, uniqueName(), ` ${entry.code.toUpperCase()} `);
  await expect(page).toHaveURL(/\/home$/);
});

test("コードが違うと案内が出て、入力した名前は残る", async ({ page, browser }) => {
  const entry = await prepareEntry(browser);
  const name = uniqueName();
  await page.goto(entry.path);
  await fillAndStart(page, name, "zzzzzz");

  await expect(page.locator("main").getByRole("alert")).toHaveText("コードをもう一度確かめてみましょう");
  await expect(page).toHaveURL(new RegExp(`${entry.path}$`));
  await expect(page.getByLabel("おなまえ")).toHaveValue(name);
  await expect(page.getByLabel("コード")).toHaveValue("zzzzzz");

  // 直せばそのまま始められる
  await page.getByLabel("コード").fill(entry.code);
  await page.getByRole("button", { name: "はじめる" }).click();
  await expect(page).toHaveURL(/\/home$/);
});

test("名前を入れずに押すと、名前の入力を案内する", async ({ page, browser }) => {
  const entry = await prepareEntry(browser);
  await page.goto(entry.path);
  await fillAndStart(page, "", entry.code);

  await expect(page.locator("main").getByRole("alert")).toHaveText("お名前を入れてみましょう(20文字まで)");
  await expect(page.getByLabel("コード")).toHaveValue(entry.code);
});

test("21文字以上の名前では、名前の入力を案内する", async ({ page, browser }) => {
  const entry = await prepareEntry(browser);
  await page.goto(entry.path);
  await fillAndStart(page, "あ".repeat(21), entry.code);

  await expect(page.locator("main").getByRole("alert")).toHaveText("お名前を入れてみましょう(20文字まで)");
  await expect(page.getByLabel("おなまえ")).toHaveValue("あ".repeat(21));
});

test("コードを5回間違えると、職員に伝えるよう案内する", async ({ page, browser }) => {
  const entry = await prepareEntry(browser);
  await page.goto(entry.path);
  await page.getByLabel("おなまえ").fill(uniqueName());
  await page.getByLabel("コード").fill("zzzzzz");

  const button = page.getByRole("button", { name: "はじめる" });
  for (let i = 0; i < 4; i++) {
    await button.click();
    await expect(page.locator("main").getByRole("alert")).toHaveText("コードをもう一度確かめてみましょう");
    // 次の送信を、前の送信が終わってから行う
    await expect(button).toBeEnabled();
  }
  await button.click();
  await expect(page.locator("main").getByRole("alert")).toHaveText("職員さんに伝えましょう");

  // 無効になった後は、正しいコードでも始められない
  await page.getByLabel("コード").fill(entry.code);
  await expect(button).toBeEnabled();
  await button.click();
  await expect(page.locator("main").getByRole("alert")).toHaveText("職員さんに伝えましょう");
  await expect(page).toHaveURL(new RegExp(`${entry.path}$`));
});

test("登録した端末では、開き直すと入力なしで5秒以内に利用者画面になる", async ({
  page,
  context,
  browser,
}) => {
  const entry = await prepareEntry(browser);
  const name = uniqueName();
  expect(await startResident(context, entry.path, name, entry.code)).toBe(201);
  await page.close();

  // ブラウザを閉じて開き直した状態。Cookie はコンテキストに残っている
  const reopened = await context.newPage();
  const startedAt = Date.now();
  await reopened.goto("/");
  await expect(reopened).toHaveURL(/\/home$/);
  await expect(reopened.getByRole("heading", { name: new RegExp(name) })).toBeVisible();
  expect(Date.now() - startedAt).toBeLessThan(5_000);
  await expect(reopened.getByRole("textbox")).toHaveCount(0);

  // 入口をもう一度開いても、入力を求めない
  await reopened.goto(entry.path);
  await expect(reopened).toHaveURL(/\/home$/);
});

test("利用者画面を開くと、端末の記憶の期限を延ばす", async ({ page, context, browser }) => {
  const entry = await prepareEntry(browser);
  expect(await startResident(context, entry.path, uniqueName(), entry.code)).toBe(201);

  const touched = page.waitForResponse(
    (response) => response.url().endsWith("/api/device/touch") && response.status() === 204,
  );
  await page.goto("/home");
  await touched;
});

test("切り替えを取り消すと、同じ利用者のまま使える", async ({ page, context, browser }) => {
  const entry = await prepareEntry(browser);
  const name = uniqueName();
  expect(await startResident(context, entry.path, name, entry.code)).toBe(201);

  await page.goto("/home");
  await page.getByRole("button", { name: "利用者を切り替える" }).click();
  await expect(page.getByRole("button", { name: "切り替える", exact: true })).toBeVisible();
  await page.getByRole("button", { name: "このまま使う" }).click();

  await expect(page.getByRole("button", { name: "切り替える", exact: true })).toHaveCount(0);
  await expect(page).toHaveURL(/\/home$/);
  await page.reload();
  await expect(page.getByRole("heading", { name: new RegExp(name) })).toBeVisible();
});

test("切り替えを確かめると、同じ入口の入力画面に戻る", async ({ page, context, browser }) => {
  const entry = await prepareEntry(browser);
  const name = uniqueName();
  expect(await startResident(context, entry.path, name, entry.code)).toBe(201);

  await page.goto("/home");
  await page.getByRole("button", { name: "利用者を切り替える" }).click();
  await page.getByRole("button", { name: "切り替える", exact: true }).click();

  await expect(page).toHaveURL(new RegExp(`${entry.path}$`));
  await expect(page.getByLabel("おなまえ")).toHaveValue("");
  await expect(page.getByText(name)).toHaveCount(0);

  // 解除した端末は、開き直しても同じ入口の入力画面になる
  await page.goto("/");
  await expect(page).toHaveURL(new RegExp(`${entry.path}$`));
  await page.goto("/home");
  await expect(page).toHaveURL(new RegExp(`${entry.path}$`));

  // 別の利用者として始められる
  const next = uniqueName("はなこ");
  await fillAndStart(page, next, entry.code);
  await expect(page).toHaveURL(/\/home$/);
  await expect(page.getByRole("heading", { name: new RegExp(next) })).toBeVisible();
});

test("入口以外から開くと、職員に入口を確かめるよう案内し、入力欄は出さない", async ({ page }) => {
  await page.goto("/");
  await expect(page).toHaveURL(/\/$/);
  await expect(page.getByText(NO_ENTRY)).toBeVisible();
  await expect(page.getByRole("textbox")).toHaveCount(0);
  await expect(page.getByRole("button")).toHaveCount(0);
  await expect(page.getByRole("link", { name: "管理者の方はこちら" })).toHaveAttribute(
    "href",
    "/admin/login",
  );

  // 登録していない端末で利用者画面を開いても、同じ案内になる
  await page.goto("/home");
  await expect(page).toHaveURL(/\/$/);
  await expect(page.getByText(NO_ENTRY)).toBeVisible();
});

test("存在しない入口と種別の違う入口では、同じ案内が出て入力欄がない", async ({ page, browser }) => {
  const entry = await prepareEntry(browser);

  await page.goto("/");
  const expected = await page.locator("main").innerText();

  for (const path of ["/e/does-not-exist", entry.adminPath]) {
    await page.goto(path);
    await expect(page.getByText(NO_ENTRY)).toBeVisible();
    await expect(page.getByRole("textbox")).toHaveCount(0);
    await expect(page.getByRole("button")).toHaveCount(0);
    // 入口があるかどうかを、画面の違いから推測できない
    expect(await page.locator("main").innerText()).toBe(expected);
  }
});

test("入口の画面にグループ名を出さない", async ({ page, browser }) => {
  const entry = await prepareEntry(browser);
  await page.goto(entry.path);
  await expect(page.getByLabel("おなまえ")).toBeVisible();
  // setupGroup が作るグループの名前
  await expect(page.getByText("ひだまり")).toHaveCount(0);
});
