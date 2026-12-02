import { expect, test } from "@playwright/test";

import { createGroup, PASSWORD, registerAdmin, uniqueEmail } from "./helpers";

/** 管理者の登録、ログイン、ログアウトと、ログイン画面への移動(US1)。 */

test("登録するとログイン状態になり、グループの作成を案内される", async ({ page }) => {
  await page.goto("/admin/register");
  await page.getByLabel("名前(ニックネーム)").fill("はなこ");
  await page.getByLabel("メールアドレス").fill(uniqueEmail());
  await page.getByLabel("パスワード").fill(PASSWORD);
  await page.getByRole("button", { name: "登録する" }).click();

  await expect(page).toHaveURL(/\/admin$/);
  await expect(page.getByRole("link", { name: "グループを作成する" })).toBeVisible();
  // 登録した名前がヘッダーに出る
  await expect(page.locator("header")).toContainText("はなこ");
});

test("「𠮷」のような文字を含む名前も、20文字(グループ名は50文字)まで入力して登録できる", async ({
  page,
}) => {
  // 「𠮷」は1文字だが、ブラウザの maxLength では2つに数えられる
  const name = "𠮷".repeat(20);
  await page.goto("/admin/register");
  await page.getByLabel("名前(ニックネーム)").fill(name);
  await expect(page.getByLabel("名前(ニックネーム)")).toHaveValue(name);
  await page.getByLabel("メールアドレス").fill(uniqueEmail());
  await page.getByLabel("パスワード").fill(PASSWORD);
  await page.getByRole("button", { name: "登録する" }).click();
  await expect(page).toHaveURL(/\/admin$/);
  await expect(page.locator("header")).toContainText(name);

  const groupName = "𠮷".repeat(50);
  await page.goto("/admin/groups/new");
  await page.getByLabel("グループ名").fill(groupName);
  await expect(page.getByLabel("グループ名")).toHaveValue(groupName);
  await page.getByRole("button", { name: "作成する" }).click();
  await expect(page.getByRole("heading", { name: groupName, level: 1 })).toBeVisible();
});

test("パスワードの長さも、絵文字などを1文字として数える", async ({ page }) => {
  await page.goto("/admin/register");
  await page.getByLabel("名前(ニックネーム)").fill("しょくいん");
  await page.getByLabel("メールアドレス").fill(uniqueEmail());
  // 「😀」は1文字だが、ブラウザの minLength では2つに数えられ、4つで8文字に見える
  await page.getByLabel("パスワード").fill("😀".repeat(4));
  await page.getByRole("button", { name: "登録する" }).click();
  await expect(page.locator("form").getByRole("alert")).toHaveText(
    "パスワードは8文字以上にしてください",
  );
  await expect(page).toHaveURL(/\/admin\/register$/);

  await page.getByLabel("パスワード").fill("😀".repeat(8));
  await page.getByRole("button", { name: "登録する" }).click();
  await expect(page).toHaveURL(/\/admin$/);
});

test("名前やグループ名が長すぎるときは、送る前に何文字までかを伝える", async ({ page }) => {
  await page.goto("/admin/register");
  await page.getByLabel("名前(ニックネーム)").fill("あ".repeat(21));
  await page.getByLabel("メールアドレス").fill(uniqueEmail());
  await page.getByLabel("パスワード").fill(PASSWORD);
  await page.getByRole("button", { name: "登録する" }).click();
  // Next.js のページの読み上げ用の要素も role="alert" なので、フォームの中に絞る
  await expect(page.locator("form").getByRole("alert")).toHaveText(
    "名前は20文字までにしてください",
  );
  await expect(page).toHaveURL(/\/admin\/register$/);

  await page.getByLabel("名前(ニックネーム)").fill("しょくいん");
  await page.getByRole("button", { name: "登録する" }).click();
  await expect(page).toHaveURL(/\/admin$/);
  await page.goto("/admin/groups/new");
  await page.getByLabel("グループ名").fill("あ".repeat(51));
  await page.getByRole("button", { name: "作成する" }).click();
  await expect(page.locator("form").getByRole("alert")).toHaveText(
    "グループ名は50文字までにしてください",
  );
  await expect(page).toHaveURL(/\/admin\/groups\/new$/);
});

test("登録の画面では、同じ名前の人がいないか確かめるよう案内する", async ({ page }) => {
  await page.goto("/admin/register");
  await expect(page.getByLabel("名前(ニックネーム)")).toHaveAccessibleDescription(
    "名前は、同じグループの他の管理者に表示されます。見分けやすいよう、同じグループに同じ名前の人がいないか確かめてください。",
  );
});

test("ログインの画面には、名前の欄を出さない", async ({ page }) => {
  await page.goto("/admin/login");
  await expect(page.getByLabel("名前(ニックネーム)")).toHaveCount(0);
});

for (const path of ["/admin/login", "/admin/register"]) {
  test(`${path} の見出しとフォームは左右中央にある`, async ({ page }) => {
    await page.goto(path);
    const width = page.viewportSize()!.width;
    for (const target of [page.getByRole("heading", { level: 1 }), page.locator("form")]) {
      const box = (await target.boundingBox())!;
      // スクロールバーの幅などの誤差を見込む
      expect(Math.abs(box.x + box.width / 2 - width / 2)).toBeLessThan(12);
    }
  });
}

test("/admin/groups/new の見出しとフォームは左右中央にあり、ヘッダーは main の外にある", async ({
  page,
  context,
}) => {
  await registerAdmin(context);
  await page.goto("/admin/groups/new");
  const main = page.locator("main");
  await expect(main.locator("header")).toHaveCount(0);
  const width = page.viewportSize()!.width;
  for (const target of [main.getByRole("heading", { level: 1 }), main.locator("form")]) {
    const box = (await target.boundingBox())!;
    expect(Math.abs(box.x + box.width / 2 - width / 2)).toBeLessThan(12);
  }
});

test("同じメールアドレスでは登録できない", async ({ page, context }) => {
  const { email } = await registerAdmin(context);
  await context.clearCookies();

  await page.goto("/admin/register");
  await page.getByLabel("名前(ニックネーム)").fill("はなこ");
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

// 後ろの2つは、`.` や `..` を正規化すると `//evil.example` になるもの
for (const next of [
  "//evil.example/",
  "https://evil.example/",
  "/\\evil.example",
  "/.//evil.example/",
  "/a/..//evil.example/",
]) {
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

  await expect(page).toHaveURL(
    /\/admin\/login\?next=%2Fadmin%2Fgroups%2Fnew&reason=session_expired$/,
  );
  // 何もしていないのにログイン画面になった理由を伝える
  await expect(page.getByRole("status")).toHaveText(
    "ログインの有効期限が切れたか、別の画面でログアウトされました。もう一度ログインしてください",
  );
  await page.getByLabel("メールアドレス").fill(email);
  await page.getByLabel("パスワード").fill(PASSWORD);
  await page.getByRole("button", { name: "ログイン" }).click();
  await expect(page).toHaveURL(/\/admin\/groups\/new$/);
});

test("初めてログイン画面へ移ったときは、理由を出さない", async ({ page }) => {
  await page.goto("/admin");
  await expect(page).toHaveURL(/\/admin\/login\?next=%2Fadmin$/);
  await expect(page.getByRole("status")).toHaveCount(0);
});

test("決まった理由のほかは、ログイン画面に出さない", async ({ page }) => {
  await page.goto("/admin/login?reason=%3Cb%3Ehello%3C%2Fb%3E");
  await expect(page.getByRole("status")).toHaveCount(0);
});

test("別のタブでログアウトすると、操作しなくてもログイン画面へ移る", async ({ context }) => {
  await registerAdmin(context);
  const group = await createGroup(context);
  const watching = await context.newPage();
  await watching.goto(`/admin/groups/${group.id}`);
  await expect(watching.getByRole("heading", { name: group.name })).toBeVisible();

  const other = await context.newPage();
  await other.goto("/admin");
  await other.getByRole("button", { name: "ログアウト" }).click();
  await expect(other).toHaveURL(/\/admin\/login$/);

  await expect(watching).toHaveURL(/\/admin\/login\?.*reason=logged_out/);
  await expect(watching.getByRole("status")).toHaveText(
    "別のタブでログアウトされました。もう一度ログインしてください",
  );
  // 前のアカウントのグループの情報は残さない
  await expect(watching.getByText(group.name)).toHaveCount(0);
});

test("ログインが切れた後にログアウトを押しても、エラーにならずログイン画面へ移る", async ({
  page,
  context,
}) => {
  await registerAdmin(context);
  await page.goto("/admin");
  const errors: Error[] = [];
  page.on("pageerror", (error) => errors.push(error));
  await context.clearCookies();

  await page.getByRole("button", { name: "ログアウト" }).click();
  await expect(page).toHaveURL(/\/admin\/login$/);
  await expect(page.getByRole("button", { name: "ログイン" })).toBeVisible();
  expect(errors).toEqual([]);
});

test("タブに戻ったときにログインが切れていたら、期限切れとして案内する", async ({
  page,
  context,
}) => {
  await registerAdmin(context);
  await page.goto("/admin");
  // 別のタブのログアウトではなく、ログインの期限が切れた(Cookie がなくなった)状態にする
  await context.clearCookies();
  await page.evaluate(() => window.dispatchEvent(new Event("focus")));

  await expect(page).toHaveURL(/\/admin\/login\?.*reason=session_expired/);
  await expect(page.getByRole("status")).toHaveText(
    "ログインの有効期限が切れたか、別の画面でログアウトされました。もう一度ログインしてください",
  );
});

test("自分のタブでログアウトとログインをした後も、別のタブのログアウトに気づく", async ({
  context,
}) => {
  const { email } = await registerAdmin(context);
  const watching = await context.newPage();
  await watching.goto("/admin");
  // 同じタブの中で、読み込み直さずにログアウトしてログインし直す
  await watching.getByRole("button", { name: "ログアウト" }).click();
  await expect(watching).toHaveURL(/\/admin\/login$/);
  await watching.getByLabel("メールアドレス").fill(email);
  await watching.getByLabel("パスワード").fill(PASSWORD);
  await watching.getByRole("button", { name: "ログイン" }).click();
  await expect(watching).toHaveURL(/\/admin$/);

  const other = await context.newPage();
  await other.goto("/admin");
  await other.getByRole("button", { name: "ログアウト" }).click();
  await expect(other).toHaveURL(/\/admin\/login$/);

  await expect(watching).toHaveURL(/\/admin\/login\?.*reason=logged_out/);
});

test("別のタブでアカウントを切り替えると、元のタブも切り替わり、通知が出る", async ({
  context,
}) => {
  await registerAdmin(context);
  const group = await createGroup(context);
  const watching = await context.newPage();
  await watching.goto(`/admin/groups/${group.id}`);
  await expect(watching.getByRole("heading", { name: group.name })).toBeVisible();

  const other = await context.newPage();
  const newEmail = uniqueEmail();
  await other.goto("/admin/register");
  await other.getByLabel("名前(ニックネーム)").fill("べつのひと");
  await other.getByLabel("メールアドレス").fill(newEmail);
  await other.getByLabel("パスワード").fill(PASSWORD);
  await other.getByRole("button", { name: "登録する" }).click();
  await expect(other).toHaveURL(/\/admin$/);

  await expect(watching).toHaveURL(/\/admin\?notice=account_switched$/);
  await expect(watching.getByRole("status")).toContainText(
    "別のタブでアカウントが切り替わったため、表示を切り替えました",
  );
  await expect(watching.locator("header")).toContainText(newEmail);
  await expect(watching.getByText(group.name)).toHaveCount(0);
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
