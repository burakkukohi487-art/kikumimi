import { expect, test } from "@playwright/test";

import { newContext, PASSWORD, uniqueEmail, uniqueName } from "./helpers";

/**
 * 展示デモの通し(SC-001、SC-008)。
 *
 * 準備に API を使わず、展示で実際に行う手順をすべて画面から操作する。
 * `--repeat-each=5` で5回連続で成功することを確かめる(quickstart.md)。
 */
test("アカウント登録から、来場者の利用開始、利用者一覧での確認まで", async ({ page, browser }) => {
  // --- 管理者: アカウントを登録して、グループを作る ---
  const startedAt = Date.now();
  await page.goto("/admin/register");
  await page.getByLabel("名前(ニックネーム)").fill("てんじ係");
  await page.getByLabel("メールアドレス").fill(uniqueEmail());
  await page.getByLabel("パスワード").fill(PASSWORD);
  await page.getByRole("button", { name: "登録する" }).click();

  await page.getByRole("link", { name: "グループを作成する" }).click();
  await page.getByLabel("グループ名").fill("展示ブース");
  await page.getByRole("button", { name: "作成する" }).click();
  await expect(page.getByRole("heading", { name: "展示ブース" })).toBeVisible();
  // SC-001。自動操作なので実際の人より速いが、手順の数と画面の遷移が増えていないことを確かめる
  expect(Date.now() - startedAt).toBeLessThan(3 * 60_000);
  await expect(page.getByText("まだ利用者がいません")).toBeVisible();

  // --- 管理者: 来場者に見せる、展示用(コード入り)の入口を表示する ---
  const menu = page.getByRole("navigation", { name: "グループのメニュー" });
  await menu.getByRole("link", { name: "招待コード" }).click();
  const resident = page.getByRole("region", { name: "利用者用の入口" });
  await expect(
    resident.getByRole("img", { name: "展示用(コード入り)の入口の QR コード" }),
  ).toBeVisible();
  // QR に入っているのと同じ URL を、画面の表示から読み取る
  const prefilled = await resident
    .locator(".admin-url")
    .filter({ hasText: "?code=" })
    .innerText();
  const url = new URL(prefilled);
  expect(url.searchParams.get("code")).toMatch(/^[a-z0-9]{6}$/);

  // --- 来場者: 自分のスマホで QR を読み取り、名前だけ入れて始める ---
  const visitor = await newContext(browser);
  const visitorPage = await visitor.newPage();
  const visitorStartedAt = Date.now();
  await visitorPage.goto(url.pathname + url.search);
  await expect(visitorPage.getByLabel("コード")).toHaveValue(url.searchParams.get("code")!);
  const name = uniqueName("らいじょう");
  await visitorPage.getByLabel("おなまえ").fill(name);
  await visitorPage.getByRole("button", { name: "はじめる" }).click();
  await expect(visitorPage).toHaveURL(/\/home$/);
  await expect(visitorPage.getByRole("heading", { name: new RegExp(name) })).toBeVisible();
  // SC-002
  expect(Date.now() - visitorStartedAt).toBeLessThan(60_000);

  // 開き直しても、入力なしで同じ利用者として使える(SC-003)
  await visitorPage.goto("/");
  await expect(visitorPage).toHaveURL(/\/home$/);
  await visitor.close();

  // --- 管理者: 利用者一覧で、来場者が登録されたことを確かめる ---
  await menu.getByRole("link", { name: "利用者一覧" }).click();
  await expect(page.getByRole("cell", { name, exact: true })).toBeVisible();
  await expect(page.getByText("まだ利用者がいません")).toHaveCount(0);
});
