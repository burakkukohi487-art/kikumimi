import { expect, test, type Page } from "@playwright/test";

import { newContext, pathOf, PASSWORD, registerAdmin, setupGroup, uniqueName } from "./helpers";

/**
 * 画面の JS が読み込み終わる前に入力しても、入力が失われない。
 *
 * ハイドレーション前に入力した値は React の状態で上書きされて消え、送信も行われない。
 * 起動直後のサーバーで admin-auth の試験がときどき落ちた原因である。遅いタブレットの
 * 利用者にも起きるので、JS の読み込みを遅らせて、入力欄が準備できてから使えることを確かめる。
 */

// JS の読み込みを遅らせる分、既定の30秒では足りない
test.setTimeout(60_000);
const AFTER_SLOW_LOAD = { timeout: 30_000 };

async function delayScripts(page: Page): Promise<void> {
  await page.route("**/_next/static/chunks/**", async (route) => {
    await new Promise((resolve) => setTimeout(resolve, 3_000));
    await route.continue();
  });
}

test("管理者のログイン", async ({ page, context }) => {
  const { email } = await registerAdmin(context);
  await context.clearCookies();
  await delayScripts(page);

  // HTML が届いた時点ですぐ操作する
  await page.goto("/admin/login?next=%2Fadmin%2Fgroups%2Fnew", { waitUntil: "commit" });
  await page.getByLabel("メールアドレス").fill(email);
  await page.getByLabel("パスワード").fill(PASSWORD);
  await page.getByRole("button", { name: "ログイン" }).click();
  await expect(page).toHaveURL(/\/admin\/groups\/new$/, AFTER_SLOW_LOAD);
});

test("利用者の利用開始", async ({ page, browser }) => {
  const admin = await newContext(browser);
  const { entries } = await setupGroup(admin);
  await admin.close();
  await delayScripts(page);

  await page.goto(pathOf(entries.resident.url), { waitUntil: "commit" });
  const name = uniqueName("たろう");
  await page.getByLabel("おなまえ").fill(name);
  await page.getByLabel("コード").fill(entries.resident.code!);
  await page.getByRole("button", { name: "はじめる" }).click();
  await expect(page).toHaveURL(/\/home$/, AFTER_SLOW_LOAD);
  await expect(page.getByRole("heading", { name: new RegExp(name) })).toBeVisible();
});
