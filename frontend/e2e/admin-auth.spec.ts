import { expect, test } from "@playwright/test";

import { PASSWORD, registerAdmin, uniqueEmail } from "./helpers";

/** 管理者の登録、ログイン、ログアウトと、ログイン画面への移動(US1)。 */

test("登録するとログイン状態になり、グループの作成を案内される", async ({ page }) => {
  await page.goto("/admin/register");
  await page.getByLabel("メールアドレス").fill(uniqueEmail());
  await page.getByLabel("パスワード").fill(PASSWORD);
  await page.getByRole("button", { name: "登録する" }).click();

  await expect(page).toHaveURL(/\/admin$/);
  await expect(page.getByRole("link", { name: "グループを作成する" })).toBeVisible();
});

test("同じメールアドレスでは登録できない", async ({ page, context }) => {
  const { email } = await registerAdmin(context);
  await context.clearCookies();

  await page.goto("/admin/register");
  await page.getByLabel("メールアドレス").fill(email);
  await page.getByLabel("パスワード").fill(PASSWORD);
  await page.getByRole("button", { name: "登録する" }).click();

  await expect(page.getByText("このメールアドレスは使えません")).toBeVisible();
});

test("ログインに失敗しても、どちらが誤りかを明かさない", async ({ page, context }) => {
  const { email } = await registerAdmin(context);
  await context.clearCookies();
  const message = "メールアドレスまたはパスワードが違います";

  await page.goto("/admin/login");
  await page.getByLabel("メールアドレス").fill(email);
  await page.getByLabel("パスワード").fill("wrong-password");
  await page.getByRole("button", { name: "ログイン" }).click();
  await expect(page.getByText(message)).toBeVisible();

  await page.getByLabel("メールアドレス").fill(uniqueEmail());
  await page.getByLabel("パスワード").fill(PASSWORD);
  await page.getByRole("button", { name: "ログイン" }).click();
  await expect(page.getByText(message)).toBeVisible();
  await expect(page).toHaveURL(/\/admin\/login/);
});

test("ログアウトすると、管理画面はログインを求める", async ({ page, context }) => {
  await registerAdmin(context);
  await page.goto("/admin");
  await page.getByRole("button", { name: "ログアウト" }).click();
  await expect(page).toHaveURL(/\/admin\/login/);

  await page.goto("/admin");
  await expect(page).toHaveURL(/\/admin\/login\?next=%2Fadmin$/);
});

test("ログイン後に、開こうとした画面へ戻る", async ({ page, context }) => {
  const { email } = await registerAdmin(context);
  await context.clearCookies();

  await page.goto("/admin/groups/new");
  await expect(page).toHaveURL(/\/admin\/login\?next=%2Fadmin%2Fgroups%2Fnew$/);

  await page.getByLabel("メールアドレス").fill(email);
  await page.getByLabel("パスワード").fill(PASSWORD);
  await page.getByRole("button", { name: "ログイン" }).click();
  await expect(page).toHaveURL(/\/admin\/groups\/new$/);
});

for (const next of ["//evil.example/", "https://evil.example/", "/\\evil.example"]) {
  test(`next に外部の URL (${next}) を渡しても外へ移動しない`, async ({ page, context }) => {
    const { email } = await registerAdmin(context);
    await context.clearCookies();

    await page.goto(`/admin/login?next=${encodeURIComponent(next)}`);
    await page.getByLabel("メールアドレス").fill(email);
    await page.getByLabel("パスワード").fill(PASSWORD);
    await page.getByRole("button", { name: "ログイン" }).click();

    await expect(page).toHaveURL(/\/admin$/);
    expect(new URL(page.url()).host).toBe(new URL(test.info().project.use.baseURL!).host);
  });
}

test("操作中にログインが切れたら、ログイン後に元の画面へ戻る", async ({ page, context }) => {
  const { email } = await registerAdmin(context);
  await page.goto("/admin/groups/new");

  // ログインの期限切れと同じ状態にする
  await context.clearCookies();
  await page.getByLabel("グループ名").fill("ひだまり");
  await page.getByRole("button", { name: "作成する" }).click();

  await expect(page).toHaveURL(/\/admin\/login\?next=%2Fadmin%2Fgroups%2Fnew$/);
  await page.getByLabel("メールアドレス").fill(email);
  await page.getByLabel("パスワード").fill(PASSWORD);
  await page.getByRole("button", { name: "ログイン" }).click();
  await expect(page).toHaveURL(/\/admin\/groups\/new$/);
});

test("ログアウトして再ログインすると、同じグループが表示される", async ({ page, context }) => {
  const { email } = await registerAdmin(context);
  await page.goto("/admin/groups/new");
  await page.getByLabel("グループ名").fill("ひだまり");
  await page.getByRole("button", { name: "作成する" }).click();
  await expect(page).toHaveURL(/\/admin\/groups\/[0-9a-f-]{36}$/);
  await expect(page.getByRole("heading", { name: "ひだまり" })).toBeVisible();

  await page.goto("/admin");
  await page.getByRole("button", { name: "ログアウト" }).click();
  await expect(page).toHaveURL(/\/admin\/login/);
  await page.getByLabel("メールアドレス").fill(email);
  await page.getByLabel("パスワード").fill(PASSWORD);
  await page.getByRole("button", { name: "ログイン" }).click();

  await expect(page).toHaveURL(/\/admin$/);
  await expect(page.getByRole("link", { name: "ひだまり" })).toBeVisible();
});
