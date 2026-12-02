import { expect, test, type Browser } from "@playwright/test";

import {
  createGroup,
  getEntries,
  newContext,
  PASSWORD,
  registerAdmin,
  startResident,
  uniqueName,
  type Group,
} from "./helpers";

/** 利用者一覧と、他のグループや利用者の端末からの隔離(US3、SC-004、SC-005)。 */

type Prepared = { email: string; group: Group; resident: string; entryUrl: string; code: string };

/** 別の管理者がグループを作り、利用者を1人登録する。 */
async function prepareGroupWithResident(browser: Browser, groupName: string): Promise<Prepared> {
  const admin = await newContext(browser);
  const { email } = await registerAdmin(admin);
  const group = await createGroup(admin, groupName);
  const entries = await getEntries(admin, group.id);
  await admin.close();

  const resident = uniqueName();
  const device = await newContext(browser);
  expect(await startResident(device, entries.resident.url, resident, entries.resident.code!)).toBe(
    201,
  );
  await device.close();
  return { email, group, resident, entryUrl: entries.resident.url, code: entries.resident.code! };
}

test("所属するグループの利用者の名前と登録日が見える", async ({ page, context, browser }) => {
  await registerAdmin(context);
  const group = await createGroup(context, "ひだまり");
  const entries = await getEntries(context, group.id);

  await page.goto(`/admin/groups/${group.id}`);
  // 利用者がいないときは、登録の方法を案内する
  await expect(page.getByText("まだ利用者がいません")).toBeVisible();
  await expect(page.getByRole("main").getByRole("link", { name: "招待コード" }).first()).toBeVisible();

  const resident = uniqueName();
  const device = await newContext(browser);
  expect(await startResident(device, entries.resident.url, resident, entries.resident.code!)).toBe(
    201,
  );
  await device.close();

  await page.reload();
  const row = page.getByRole("row", { name: new RegExp(resident) });
  await expect(row).toBeVisible();
  // 登録日は年月日で表示する
  await expect(row).toContainText(/\d{4}\/\d{1,2}\/\d{1,2}/);
  await expect(page.getByText("まだ利用者がいません")).toHaveCount(0);
});

test("利用者の登録を解除すると、一覧から消え、端末は入力画面に戻る", async ({
  page,
  context,
  browser,
}) => {
  await registerAdmin(context);
  const group = await createGroup(context, "ひだまり");
  const entries = await getEntries(context, group.id);
  const resident = uniqueName();
  const device = await newContext(browser);
  expect(await startResident(device, entries.resident.url, resident, entries.resident.code!)).toBe(
    201,
  );

  await page.goto(`/admin/groups/${group.id}`);
  const row = page.getByRole("row", { name: new RegExp(resident) });
  // 確認で取り消すと、何も変わらない
  page.once("dialog", (dialog) => void dialog.dismiss());
  await row.getByRole("button", { name: `${resident}さんの登録を解除する` }).click();
  await expect(row).toBeVisible();

  page.once("dialog", (dialog) => {
    expect(dialog.message()).toContain("元に戻せません");
    void dialog.accept();
  });
  await row.getByRole("button", { name: `${resident}さんの登録を解除する` }).click();
  await expect(page.getByRole("row", { name: new RegExp(resident) })).toHaveCount(0);
  await expect(page.getByText("まだ利用者がいません")).toBeVisible();

  // 解除した利用者の端末は、開き直すと同じ入口の入力画面になる
  const devicePage = await device.newPage();
  await devicePage.goto("/");
  await expect(devicePage).toHaveURL(/\/e\//);
  await expect(devicePage.getByLabel("おなまえ")).toBeVisible();
  await device.close();
});

test("グループを切り替えると、選んだグループの利用者だけが見える", async ({
  page,
  context,
  browser,
}) => {
  await registerAdmin(context);
  const groups = [await createGroup(context, "ひだまり"), await createGroup(context, "こもれび")];
  const names: string[] = [];
  for (const group of groups) {
    const entries = await getEntries(context, group.id);
    const name = uniqueName();
    const device = await newContext(browser);
    expect(await startResident(device, entries.resident.url, name, entries.resident.code!)).toBe(
      201,
    );
    await device.close();
    names.push(name);
  }

  await page.goto(`/admin/groups/${groups[0].id}`);
  await expect(page.getByRole("heading", { name: "ひだまり" })).toBeVisible();
  await expect(page.getByText(names[0])).toBeVisible();
  await expect(page.getByText(names[1])).toHaveCount(0);

  // グループが増えてもはみ出さないよう、モーダルの一覧から選ぶ
  await page.getByRole("button", { name: "グループを切り替える" }).click();
  const dialog = page.getByRole("dialog", { name: "グループを選ぶ" });
  await expect(dialog.getByRole("link", { name: /ひだまり/ })).toHaveAttribute(
    "aria-current",
    "page",
  );
  await dialog.getByRole("link", { name: "こもれび" }).click();
  await expect(page).toHaveURL(new RegExp(`/admin/groups/${groups[1].id}$`));
  await expect(dialog).toBeHidden();
  await expect(page.getByRole("heading", { name: "こもれび" })).toBeVisible();
  await expect(page.getByText(names[1])).toBeVisible();
  await expect(page.getByText(names[0])).toHaveCount(0);
});

test("招待コードなどの画面でもグループを切り替えられ、同じ画面のまま移る", async ({
  page,
  context,
}) => {
  await registerAdmin(context);
  const groups = [await createGroup(context, "ひだまり"), await createGroup(context, "こもれび")];

  for (const sub of ["invites", "requests", "members"]) {
    await page.goto(`/admin/groups/${groups[0].id}/${sub}`);
    await expect(page.getByRole("heading", { name: "ひだまり", level: 1 })).toBeVisible();
    await page.getByRole("button", { name: "グループを切り替える" }).click();
    await page
      .getByRole("dialog", { name: "グループを選ぶ" })
      .getByRole("link", { name: "こもれび" })
      .click();
    await expect(page).toHaveURL(new RegExp(`/admin/groups/${groups[1].id}/${sub}$`));
    await expect(page.getByRole("heading", { name: "こもれび", level: 1 })).toBeVisible();
  }

  // Esc で、選ばずに閉じられる
  await page.getByRole("button", { name: "グループを切り替える" }).click();
  await expect(page.getByRole("dialog", { name: "グループを選ぶ" })).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(page.getByRole("dialog", { name: "グループを選ぶ" })).toBeHidden();
});

test("他のグループの URL を開いても 404 の画面になり、情報が見えない", async ({
  page,
  context,
  browser,
}) => {
  const other = await prepareGroupWithResident(browser, "よそのグループ");
  await registerAdmin(context);
  await createGroup(context, "ひだまり");

  // 存在しないグループの画面と比べる。違いがあると、グループの存在が分かってしまう
  await page.goto("/admin/groups/00000000-0000-4000-8000-000000000000");
  await expect(page.getByRole("heading", { name: "ページが見つかりません" })).toBeVisible();
  const missing = await page.locator("body").innerText();

  for (const suffix of ["", "/invites"]) {
    const response = await page.goto(`/admin/groups/${other.group.id}${suffix}`);
    expect(response?.status()).toBe(404);
    await expect(page.getByRole("heading", { name: "ページが見つかりません" })).toBeVisible();
    await expect(page.getByText(other.resident)).toHaveCount(0);
    await expect(page.getByText("よそのグループ")).toHaveCount(0);
    expect(await page.locator("body").innerText()).toBe(missing);
  }

  // 自分のグループの一覧にも、他のグループは出ない
  await page.goto("/admin");
  await expect(page.getByRole("link", { name: "ひだまり" })).toBeVisible();
  await expect(page.getByText("よそのグループ")).toHaveCount(0);
});

test("利用者の端末から管理画面を開くと、ログインを求められる", async ({ page, context, browser }) => {
  const prepared = await prepareGroupWithResident(browser, "ひだまり");
  // この端末を、同じグループの利用者として登録する
  const name = uniqueName("はなこ");
  expect(await startResident(context, prepared.entryUrl, name, prepared.code)).toBe(201);

  for (const path of ["/admin", `/admin/groups/${prepared.group.id}`]) {
    await page.goto(path);
    await expect(page).toHaveURL(new RegExp(`/admin/login\\?next=${encodeURIComponent(path)}$`));
    await expect(page.getByText(prepared.resident)).toHaveCount(0);
    await expect(page.getByText("ひだまり")).toHaveCount(0);
  }

  // 利用者の端末の Cookie では、API からも取得できない
  const api = await context.request.get(`/api/groups/${prepared.group.id}/residents`);
  expect(api.status()).toBe(401);
});

/** 同じブラウザで管理者と利用者を同時に使わせない。先に使っている方を優先する(FR-044、R19)。 */
test.describe("管理者と利用者の同時利用", () => {
  test("利用者として利用中のブラウザでは、ログインも登録もできず、切り替えを案内する", async ({
    page,
    context,
    browser,
  }) => {
    const prepared = await prepareGroupWithResident(browser, "ひだまり");
    const name = uniqueName("はなこ");
    expect(await startResident(context, prepared.entryUrl, name, prepared.code)).toBe(201);

    for (const path of ["/admin/login", "/admin/register"]) {
      await page.goto(path);
      await expect(page.getByRole("status")).toContainText("利用者を切り替える");
      await expect(page.getByLabel("メールアドレス")).toHaveCount(0);
    }

    // 画面を通さずに API を呼んでも、ログインできない
    const login = await context.request.post("/api/auth/login", {
      data: { email: prepared.email, password: PASSWORD },
    });
    expect(login.status()).toBe(409);

    // 案内のリンクから利用者の画面へ行き、切り替えるとログインできる
    await page.getByRole("link", { name: "利用者の画面を開く" }).click();
    await expect(page).toHaveURL(/\/home$/);
    await page.getByRole("button", { name: "利用者を切り替える" }).click();
    await page.getByRole("button", { name: "切り替える" }).click();
    await expect(page).toHaveURL(/\/e\//);

    await page.goto(`/admin/groups/${prepared.group.id}`);
    await page.getByLabel("メールアドレス").fill(prepared.email);
    await page.getByLabel("パスワード").fill(PASSWORD);
    await page.getByRole("button", { name: "ログイン" }).click();
    await expect(page.getByText(name)).toBeVisible();
  });

  test("管理者としてログイン中のブラウザでは、利用者として始められず、ログアウトを案内する", async ({
    page,
    context,
    browser,
  }) => {
    const prepared = await prepareGroupWithResident(browser, "ひだまり");
    await page.goto("/admin/login");
    await page.getByLabel("メールアドレス").fill(prepared.email);
    await page.getByLabel("パスワード").fill(PASSWORD);
    await page.getByRole("button", { name: "ログイン" }).click();
    await expect(page).toHaveURL(/\/admin$/);

    await page.goto(new URL(prepared.entryUrl).pathname);
    await expect(page.getByRole("status")).toContainText("ログアウトしてから");
    await expect(page.getByLabel("おなまえ")).toHaveCount(0);

    // 画面を通さずに API を呼んでも始められない
    expect(await startResident(context, prepared.entryUrl, uniqueName(), prepared.code)).toBe(
      409,
    );

    // ログアウトすると始められる
    await page.getByRole("link", { name: "管理画面を開く" }).click();
    await page.getByRole("button", { name: "ログアウト" }).click();
    await expect(page).toHaveURL(/\/admin\/login/);
    await page.goto(new URL(prepared.entryUrl).pathname);
    await page.getByLabel("おなまえ").fill(uniqueName("はなこ"));
    await page.getByLabel("コード").fill(prepared.code);
    await page.getByRole("button", { name: "はじめる" }).click();
    await expect(page).toHaveURL(/\/home$/);
  });
});
