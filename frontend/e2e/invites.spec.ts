import { expect, test, type Page } from "@playwright/test";

import {
  addMember,
  applyToJoin,
  createGroup,
  getEntries,
  issueAdminCode,
  newContext,
  PASSWORD,
  pathOf,
  registerAdmin,
  startResident,
  tokenOf,
  uniqueEmail,
  uniqueName,
} from "./helpers";

/** 招待コードの発行と管理、参加申請、オーナー権限(US4)。 */

const section = (page: Page, name: string) => page.getByRole("region", { name });

/** 次に出る確認のダイアログの文言を受け取り、OK かキャンセルで閉じる。 */
function answerNextDialog(page: Page, accept: boolean): Promise<string> {
  return new Promise((resolve) => {
    page.once("dialog", async (dialog) => {
      const message = dialog.message();
      await (accept ? dialog.accept() : dialog.dismiss());
      resolve(message);
    });
  });
}

test.describe("招待コードの画面", () => {
  test("オーナーには、利用者用と管理者用の入口、コード、QR が見える", async ({ page, context }) => {
    await registerAdmin(context);
    const group = await createGroup(context);
    const entries = await getEntries(context, group.id);

    await page.goto(`/admin/groups/${group.id}/invites`);
    const resident = section(page, "利用者用の入口");
    await expect(resident.getByText(entries.resident.code!, { exact: true })).toBeVisible();
    await expect(resident.getByText(entries.resident.url, { exact: true })).toBeVisible();
    await expect(resident.getByText("有効", { exact: true })).toBeVisible();
    // QR は外部のサービスを使わず、ブラウザの中で作る(R11)
    for (const name of ["利用者用の入口の QR コード", "展示用(コード入り)の入口の QR コード"]) {
      await expect(resident.getByRole("img", { name })).toHaveAttribute(
        "src",
        /^data:image\/png;base64,/,
      );
    }
    await expect(resident.getByText(entries.resident.prefilled_url!, { exact: true })).toBeVisible();

    const admin = section(page, "管理者用の入口");
    await expect(admin.getByText("未発行")).toBeVisible();
    await expect(admin.getByText(entries.admin!.url, { exact: true })).toBeVisible();
    await expect(admin.getByRole("img", { name: "管理者用の入口の QR コード" })).toBeVisible();
  });

  test("入口のリンクとコードを、ボタンでコピーできる", async ({ page, context }) => {
    await context.grantPermissions(["clipboard-read", "clipboard-write"]);
    await registerAdmin(context);
    const group = await createGroup(context);

    // 未発行のコードは、コピーするものがないのでボタンを出さない
    await page.goto(`/admin/groups/${group.id}/invites`);
    await expect(
      section(page, "管理者用の入口").getByRole("button", { name: "管理者用のコードをコピー" }),
    ).toHaveCount(0);

    const invite = await issueAdminCode(context, group.id);
    const entries = await getEntries(context, group.id);
    await page.reload();
    const cases = [
      { region: "利用者用の入口", name: "利用者用のコードをコピー", value: entries.resident.code! },
      { region: "利用者用の入口", name: "利用者用の入口のリンクをコピー", value: entries.resident.url },
      {
        region: "利用者用の入口",
        name: "展示用(コード入り)の入口のリンクをコピー",
        value: entries.resident.prefilled_url!,
      },
      { region: "管理者用の入口", name: "管理者用のコードをコピー", value: invite.code },
      { region: "管理者用の入口", name: "管理者用の入口のリンクをコピー", value: entries.admin!.url },
    ];
    for (const { region, name, value } of cases) {
      const button = section(page, region).getByRole("button", { name });
      await button.click();
      await expect(button.locator("xpath=..").getByRole("status")).toHaveText("コピーしました");
      expect(await page.evaluate(() => navigator.clipboard.readText())).toBe(value);
    }
  });

  test("管理者用のコードを発行して、無効にできる", async ({ page, context }) => {
    await registerAdmin(context);
    const group = await createGroup(context);

    await page.goto(`/admin/groups/${group.id}/invites`);
    const admin = section(page, "管理者用の入口");
    await admin.getByRole("button", { name: "コードを発行する" }).click();

    await expect(admin.getByText("有効", { exact: true })).toBeVisible();
    await expect(admin.getByText("有効期限")).toBeVisible();
    const code = (await getEntries(context, group.id)).admin!.code!;
    await expect(admin.getByText(code, { exact: true })).toBeVisible();

    // 管理者用にはコード入りの入口がないので、確認なしで無効にする
    await admin.getByRole("button", { name: "コードを無効にする" }).click();
    await expect(admin.getByText("無効", { exact: true })).toBeVisible();
    await expect(admin.getByText(code, { exact: true })).toHaveCount(0);
    await expect(admin.getByRole("button", { name: "コードを発行する" })).toBeVisible();
  });

  test("利用者用の再発行と無効化の前に、コード入りの QR が使えなくなると知らせる", async ({
    page,
    context,
  }) => {
    await registerAdmin(context);
    const group = await createGroup(context);
    const before = (await getEntries(context, group.id)).resident;

    await page.goto(`/admin/groups/${group.id}/invites`);
    const resident = section(page, "利用者用の入口");

    // 取り消すと、コードは変わらない
    let dialog = answerNextDialog(page, false);
    await resident.getByRole("button", { name: "コードを再発行する" }).click();
    expect(await dialog).toContain("コード入り");
    await expect(resident.getByText(before.code!, { exact: true })).toBeVisible();
    expect((await getEntries(context, group.id)).resident.code).toBe(before.code);

    // 確かめて進めると、新しいコードになり、入口のリンクは変わらない
    dialog = answerNextDialog(page, true);
    await resident.getByRole("button", { name: "コードを再発行する" }).click();
    expect(await dialog).toContain("使えなくなります");
    await expect(resident.getByText(before.code!, { exact: true })).toHaveCount(0);
    const after = (await getEntries(context, group.id)).resident;
    expect(after.code).not.toBe(before.code);
    expect(after.url).toBe(before.url);
    await expect(resident.getByText(after.code!, { exact: true })).toBeVisible();
    await expect(resident.getByText(after.prefilled_url!, { exact: true })).toBeVisible();

    // 無効にすると、コード入りの入口は出さない
    dialog = answerNextDialog(page, true);
    await resident.getByRole("button", { name: "コードを無効にする" }).click();
    expect(await dialog).toContain("コード入り");
    await expect(resident.getByText("無効", { exact: true })).toBeVisible();
    await expect(resident.getByRole("img", { name: /展示用/ })).toHaveCount(0);
    await expect(resident.getByText("コードを発行すると、コード入りの入口を表示します")).toBeVisible();
  });

  test("メンバーには、管理者用のコードと入口が見えない", async ({ page, context, browser }) => {
    await registerAdmin(context);
    const group = await createGroup(context);
    const member = await addMember(browser, context, group.id);
    const invite = await issueAdminCode(context, group.id);

    const memberPage = await member.context.newPage();
    await memberPage.goto(`/admin/groups/${group.id}/invites`);
    await expect(section(memberPage, "利用者用の入口")).toBeVisible();
    await expect(section(memberPage, "管理者用の入口")).toHaveCount(0);
    const body = await memberPage.locator("body").innerText();
    expect(body).not.toContain(invite.code);
    expect(body).not.toContain(tokenOf(invite.url));
    // メンバーの一覧はメンバーも見られるので、リンクは出す(付与と取り消しは一覧の画面で隠す)
    await expect(memberPage.getByRole("link", { name: "メンバー", exact: true })).toBeVisible();

    // メンバーも、利用者用のコードは再発行できる
    const before = (await getEntries(member.context, group.id)).resident.code;
    void answerNextDialog(memberPage, true);
    await section(memberPage, "利用者用の入口")
      .getByRole("button", { name: "コードを再発行する" })
      .click();
    await expect(memberPage.getByText(before!, { exact: true })).toHaveCount(0);
    await member.context.close();

    // オーナーには見える
    await page.goto(`/admin/groups/${group.id}/invites`);
    await expect(section(page, "管理者用の入口").getByText(invite.code, { exact: true })).toBeVisible();
  });
});

test.describe("コード入りの入口", () => {
  test("コードが入力済みで、名前だけで始められ、アドレスバーにコードが残らない", async ({
    page,
    browser,
  }) => {
    const admin = await newContext(browser);
    await registerAdmin(admin);
    const group = await createGroup(admin);
    const entries = await getEntries(admin, group.id);
    await admin.close();

    await page.goto(pathOf(entries.resident.prefilled_url!));
    await expect(page.getByLabel("コード")).toHaveValue(entries.resident.code!);
    // 表示した後は、URL からコードを消す
    await expect(page).toHaveURL(new RegExp(`${pathOf(entries.resident.url)}$`));
    expect(page.url()).not.toContain(entries.resident.code!);

    const name = uniqueName();
    await page.getByLabel("おなまえ").fill(name);
    await page.getByRole("button", { name: "はじめる" }).click();
    await expect(page).toHaveURL(/\/home$/);
    await expect(page.getByRole("heading", { name: new RegExp(name) })).toBeVisible();
  });

  test("再発行の前のコード入りの入口では、コードを確かめるよう案内する", async ({ page, browser }) => {
    const admin = await newContext(browser);
    await registerAdmin(admin);
    const group = await createGroup(admin);
    const old = (await getEntries(admin, group.id)).resident;
    const reissue = await admin.request.post(`/api/groups/${group.id}/entries/resident/issue`);
    expect(reissue.status()).toBe(200);
    await admin.close();

    await page.goto(pathOf(old.prefilled_url!));
    await page.getByLabel("おなまえ").fill(uniqueName());
    await page.getByRole("button", { name: "はじめる" }).click();
    await expect(page.locator("main").getByRole("alert")).toHaveText(
      "コードをもう一度確かめてみましょう",
    );
  });
});

test.describe("参加申請", () => {
  test("申請して承認されると、グループの利用者が見えるようになる", async ({
    page,
    context,
    browser,
  }) => {
    // オーナーがグループと利用者を用意し、管理者用のコードを発行する
    const owner = await newContext(browser);
    await registerAdmin(owner);
    const group = await createGroup(owner, "ひだまり");
    const entries = await getEntries(owner, group.id);
    const resident = uniqueName();
    const device = await newContext(browser);
    expect(await startResident(device, entries.resident.url, resident, entries.resident.code!)).toBe(
      201,
    );
    await device.close();
    const invite = await issueAdminCode(owner, group.id);

    // 招待された管理者は、ログインしていなければログインしてから入口へ戻る
    const { email } = await registerAdmin(context);
    await context.clearCookies();
    const entryPath = pathOf(invite.url);
    await page.goto(entryPath);
    await expect(page).toHaveURL(/\/admin\/login\?next=/);
    await page.getByLabel("メールアドレス").fill(email);
    await page.getByLabel("パスワード").fill(PASSWORD);
    await page.getByRole("button", { name: "ログイン" }).click();
    await expect(page).toHaveURL(new RegExp(`${entryPath}$`));
    // 正しいコードを入れるまで、グループ名は出さない
    await expect(page.getByText("ひだまり")).toHaveCount(0);

    // 誤ったコードでは申請できない
    await page.getByLabel("招待コード").fill("zzzzzz");
    await page.getByRole("button", { name: "参加を申請する" }).click();
    await expect(page.locator("main").getByRole("alert")).toHaveText("コードが違います");

    await page.getByLabel("招待コード").fill(invite.code.toUpperCase());
    await page.getByRole("button", { name: "参加を申請する" }).click();
    await expect(page.getByText("「ひだまり」への参加を申請しました")).toBeVisible();

    // 承認の前は、状態だけが見え、グループは開けない
    await page.goto("/admin");
    const mine = section(page, "参加の申請");
    await expect(mine.getByText("「ひだまり」")).toBeVisible();
    await expect(mine.getByText(/確認待ち/)).toBeVisible();
    await expect(page.getByRole("link", { name: "ひだまり" })).toHaveCount(0);
    const blocked = await page.goto(`/admin/groups/${group.id}`);
    expect(blocked?.status()).toBe(404);
    await expect(page.getByText(resident)).toHaveCount(0);

    // オーナーの画面に通知が出て、申請の画面で承認できる
    const ownerPage = await owner.newPage();
    await ownerPage.goto(`/admin/groups/${group.id}`);
    const notice = ownerPage.getByRole("status", { name: "お知らせ" });
    await expect(notice).toContainText("管理者の参加申請が 1 件あります");
    await notice.getByRole("link", { name: "申請を確認する" }).click();
    await expect(ownerPage).toHaveURL(new RegExp(`/admin/groups/${group.id}/requests$`));
    await expect(ownerPage.getByRole("cell", { name: email, exact: true })).toBeVisible();
    await ownerPage.getByRole("button", { name: `${email}の申請を承認する` }).click();
    await expect(ownerPage.getByText("未処理の参加申請はありません")).toBeVisible();
    await ownerPage.goto(`/admin/groups/${group.id}`);
    await expect(ownerPage.getByRole("status", { name: "お知らせ" })).toHaveCount(0);
    await owner.close();

    // 承認の後は、メンバーとして利用者一覧が見える
    await page.goto("/admin");
    await expect(section(page, "参加の申請")).toHaveCount(0);
    await page.getByRole("link", { name: "ひだまり" }).click();
    await expect(page.getByText(resident)).toBeVisible();
  });

  test("空白だけのコードは送らず、入力ミスにも数えない", async ({ context, browser }) => {
    await registerAdmin(context);
    const group = await createGroup(context, "ひだまり");
    const invite = await issueAdminCode(context, group.id);

    const applicant = await newContext(browser);
    await registerAdmin(applicant);
    const page = await applicant.newPage();
    await page.goto(pathOf(invite.url));
    // 5回送っても、管理者用のコードは無効にならない(入力ミスは5回で無効になる)
    for (let i = 0; i < 5; i++) {
      await page.getByLabel("招待コード").fill("   ");
      await page.getByRole("button", { name: "参加を申請する" }).click();
      await expect(page.locator("main").getByRole("alert")).toHaveText(
        "招待コードを入力してください",
      );
    }
    await page.getByLabel("招待コード").fill(invite.code);
    await page.getByRole("button", { name: "参加を申請する" }).click();
    await expect(page.getByText("「ひだまり」への参加を申請しました")).toBeVisible();
    await applicant.close();
  });

  test("却下されると、グループは開けず、却下されたことが分かる", async ({ page, context, browser }) => {
    const owner = await newContext(browser);
    await registerAdmin(owner);
    const group = await createGroup(owner, "ひだまり");
    const invite = await issueAdminCode(owner, group.id);

    const { email } = await registerAdmin(context);
    expect(await applyToJoin(context, invite.url, invite.code)).toBe(202);

    const ownerPage = await owner.newPage();
    await ownerPage.goto(`/admin/groups/${group.id}/requests`);
    await ownerPage.getByRole("button", { name: `${email}の申請を却下する` }).click();
    await expect(ownerPage.getByText("未処理の参加申請はありません")).toBeVisible();
    await owner.close();

    await page.goto("/admin");
    await expect(section(page, "参加の申請").getByText(/却下されました/)).toBeVisible();
    await expect(page.getByRole("link", { name: "ひだまり" })).toHaveCount(0);
    const blocked = await page.goto(`/admin/groups/${group.id}`);
    expect(blocked?.status()).toBe(404);
  });

  test("すでに参加している管理者には、入口を開いた時点で参加済みと案内する", async ({
    page,
    context,
  }) => {
    await registerAdmin(context);
    const group = await createGroup(context, "ひだまり");
    const invite = await issueAdminCode(context, group.id);

    // コードを入力する前に分かる(FR-045)
    await page.goto(pathOf(invite.url));
    await expect(page.getByRole("status")).toContainText("すでに「ひだまり」に参加しています");
    await expect(page.getByLabel("招待コード")).toHaveCount(0);
    await page.getByRole("link", { name: "グループを開く" }).click();
    await expect(page).toHaveURL(new RegExp(`/admin/groups/${group.id}$`));
  });

  test("申請中の管理者には、入口を開いた時点で申請中と案内する", async ({ context, browser }) => {
    await registerAdmin(context);
    const group = await createGroup(context, "ひだまり");
    const invite = await issueAdminCode(context, group.id);

    const applicant = await newContext(browser);
    await registerAdmin(applicant);
    const page = await applicant.newPage();
    await page.goto(pathOf(invite.url));
    // まだ申請していない管理者には、グループ名を出さない(FR-040)
    await expect(page.getByLabel("招待コード")).toBeVisible();
    await expect(page.getByText("ひだまり")).toHaveCount(0);

    expect(await applyToJoin(applicant, invite.url, invite.code)).toBe(202);
    await page.reload();
    await expect(page.getByRole("status")).toContainText("「ひだまり」への参加を申請中です");
    await expect(page.getByLabel("招待コード")).toHaveCount(0);
    await applicant.close();
  });

  test("利用者用の入口や存在しない入口では、参加の画面を出さない", async ({ page, context }) => {
    await registerAdmin(context);
    const group = await createGroup(context);
    const entries = await getEntries(context, group.id);

    for (const token of [tokenOf(entries.resident.url), "does-not-exist"]) {
      const response = await page.goto(`/admin/e/${token}`);
      expect(response?.status()).toBe(404);
      await expect(page.getByRole("heading", { name: "ページが見つかりません" })).toBeVisible();
      await expect(page.getByLabel("招待コード")).toHaveCount(0);
    }
  });

  test("メンバーには、参加申請の一覧と件数を見せない", async ({ context, browser }) => {
    await registerAdmin(context);
    const group = await createGroup(context);
    const member = await addMember(browser, context, group.id);
    const invite = await issueAdminCode(context, group.id);
    const applicant = await newContext(browser);
    const applicantEmail = uniqueEmail();
    await registerAdmin(applicant, applicantEmail);
    expect(await applyToJoin(applicant, invite.url, invite.code)).toBe(202);
    await applicant.close();

    const memberPage = await member.context.newPage();
    await memberPage.goto(`/admin/groups/${group.id}`);
    await expect(memberPage.getByRole("status", { name: "お知らせ" })).toHaveCount(0);
    await memberPage.goto(`/admin/groups/${group.id}/requests`);
    await expect(memberPage.getByText("オーナーが行います")).toBeVisible();
    await expect(memberPage.getByText(applicantEmail)).toHaveCount(0);
    await member.context.close();
  });
});

test.describe("入力ミスによる無効化の通知", () => {
  test("利用者用のコードが無効になると全管理者に知らせ、再発行で消える", async ({
    page,
    context,
    browser,
  }) => {
    await registerAdmin(context);
    const group = await createGroup(context);
    const member = await addMember(browser, context, group.id);
    const entries = await getEntries(context, group.id);

    const device = await newContext(browser);
    for (let i = 0; i < 5; i++) {
      await startResident(device, entries.resident.url, uniqueName(), "zzzzzz");
    }
    await device.close();

    // メンバーにも知らせる(FR-036)
    const memberPage = await member.context.newPage();
    await memberPage.goto(`/admin/groups/${group.id}`);
    await expect(memberPage.getByRole("status", { name: "お知らせ" })).toContainText(
      "利用者用のコードが、入力ミスが続いたため無効になりました",
    );
    await member.context.close();

    await page.goto(`/admin/groups/${group.id}`);
    const notice = page.getByRole("status", { name: "お知らせ" });
    await expect(notice).toContainText("利用者用のコードが、入力ミスが続いたため無効になりました");
    await notice.getByRole("link", { name: "コードを再発行する" }).click();

    const resident = section(page, "利用者用の入口");
    await expect(resident.getByText("無効", { exact: true })).toBeVisible();
    await expect(resident.getByText("入力ミスが5回続いたため")).toBeVisible();
    // コードがないので、確認なしで発行する
    await resident.getByRole("button", { name: "コードを発行する" }).click();
    await expect(resident.getByText("有効", { exact: true })).toBeVisible();

    await page.goto(`/admin/groups/${group.id}`);
    await expect(page.getByRole("status", { name: "お知らせ" })).toHaveCount(0);
  });
});

test("参加の申請の画面は、ヘッダーの外の本文を main で囲み、左右中央にそろえる", async ({
  page,
  context,
  browser,
}) => {
  await registerAdmin(context);
  const group = await createGroup(context);
  const invite = await issueAdminCode(context, group.id);

  const applicant = await newContext(browser);
  await registerAdmin(applicant);
  const applicantPage = await applicant.newPage();
  await applicantPage.goto(pathOf(invite.url));

  const main = applicantPage.locator("main");
  await expect(main.locator("header")).toHaveCount(0);
  await expect(applicantPage.locator("header")).toBeVisible();
  const width = applicantPage.viewportSize()!.width;
  const centerOf = async (target: ReturnType<Page["locator"]>) => {
    const box = (await target.boundingBox())!;
    return box.x + box.width / 2;
  };
  for (const target of [main.getByRole("heading", { level: 1 }), main.locator("form")]) {
    expect(Math.abs((await centerOf(target)) - width / 2)).toBeLessThan(12);
  }

  // 申請した後の結果も、同じく中央に出す
  await main.getByLabel("招待コード").fill(invite.code);
  await main.getByRole("button", { name: "参加を申請する" }).click();
  const result = main.getByRole("status");
  await expect(result).toContainText("への参加を申請しました");
  expect(Math.abs((await centerOf(result)) - width / 2)).toBeLessThan(12);
  await applicant.close();
  await page.close();
});

test.describe("オーナー権限", () => {
  test("権限を付与して取り消せる。最後のオーナーは取り消せず、理由を表示する", async ({
    page,
    context,
    browser,
  }) => {
    const { email: ownerEmail } = await registerAdmin(context);
    const group = await createGroup(context);
    const member = await addMember(browser, context, group.id);

    await page.goto(`/admin/groups/${group.id}/members`);
    const memberRow = page.getByRole("row", { name: new RegExp(member.email) });
    const ownerRow = page.getByRole("row", { name: new RegExp(ownerEmail) });
    await expect(memberRow.getByRole("cell", { name: "メンバー", exact: true })).toBeVisible();
    await expect(ownerRow).toContainText("(自分)");

    // オーナーが1名の間は、自分の権限を取り消せない
    await ownerRow.getByRole("button", { name: "オーナー権限を取り消す" }).click();
    await expect(ownerRow.getByRole("alert")).toHaveText("グループには1名以上のオーナーが必要です");
    await expect(ownerRow.getByRole("cell", { name: "オーナー", exact: true })).toBeVisible();

    // 付与すると、相手はオーナーの画面を使えるようになる
    await memberRow.getByRole("button", { name: "オーナーにする" }).click();
    await expect(memberRow.getByRole("cell", { name: "オーナー", exact: true })).toBeVisible();
    const memberPage = await member.context.newPage();
    await memberPage.goto(`/admin/groups/${group.id}/members`);
    await expect(memberPage.getByRole("row", { name: new RegExp(ownerEmail) })).toBeVisible();

    // 取り消すと、相手は一覧を見られるが、付与と取り消しはできなくなる
    await memberRow.getByRole("button", { name: "オーナー権限を取り消す" }).click();
    await expect(memberRow.getByRole("cell", { name: "メンバー", exact: true })).toBeVisible();
    await memberPage.reload();
    await expect(memberPage.getByRole("row", { name: new RegExp(ownerEmail) })).toBeVisible();
    await expect(memberPage.getByRole("button", { name: /オーナー/ })).toHaveCount(0);
    await member.context.close();
  });

  test("メンバーも一覧を見られるが、付与と取り消しのボタンはない", async ({
    context,
    browser,
  }) => {
    const { email: ownerEmail } = await registerAdmin(context);
    const group = await createGroup(context);
    const member = await addMember(browser, context, group.id);

    // メンバーの画面には、メニューから行ける
    const memberPage = await member.context.newPage();
    await memberPage.goto(`/admin/groups/${group.id}`);
    await memberPage.getByRole("link", { name: "メンバー", exact: true }).click();

    await expect(memberPage).toHaveURL(new RegExp(`/admin/groups/${group.id}/members$`));
    await expect(memberPage.getByRole("row", { name: new RegExp(ownerEmail) })).toBeVisible();
    await expect(memberPage.getByRole("row", { name: new RegExp(member.email) })).toContainText(
      "(自分)",
    );
    await expect(memberPage.getByRole("button", { name: /オーナー/ })).toHaveCount(0);
    // 他の管理者を外すボタンもなく、自分の行に「グループを抜ける」だけがある
    await expect(memberPage.getByRole("button", { name: /グループから外す/ })).toHaveCount(0);
    await expect(memberPage.getByRole("button", { name: "グループを抜ける" })).toHaveCount(1);
    // 補助関数は全員を同じ名前で登録する。名前が重なっても、メールアドレスで見分けられる
    const ownerRow = memberPage.getByRole("row", { name: new RegExp(ownerEmail) });
    await expect(ownerRow.getByRole("cell").nth(0)).toHaveText("しょくいん");
    await expect(ownerRow.getByRole("cell").nth(1)).toHaveText(ownerEmail);
    await member.context.close();
  });

  test("オーナーはメンバーをグループから外せ、外されたメンバーはグループを開けない", async ({
    page,
    context,
    browser,
  }) => {
    await registerAdmin(context);
    const group = await createGroup(context, "ひだまり");
    const member = await addMember(browser, context, group.id);
    // 外される前から、メンバーが招待コードの画面を開いている
    const openPage = await member.context.newPage();
    await openPage.goto(`/admin/groups/${group.id}/invites`);
    await expect(openPage.getByRole("heading", { name: "ひだまり", level: 1 })).toBeVisible();

    await page.goto(`/admin/groups/${group.id}/members`);
    const memberRow = page.getByRole("row", { name: new RegExp(member.email) });
    // 取り消すと確認を閉じるだけで、何も変わらない
    const cancelled = answerNextDialog(page, false);
    await memberRow.getByRole("button", { name: /グループから外す/ }).click();
    expect(await cancelled).toContain("外しますか");
    await expect(memberRow).toBeVisible();

    const accepted = answerNextDialog(page, true);
    await memberRow.getByRole("button", { name: /グループから外す/ }).click();
    await accepted;
    await expect(page.getByRole("row", { name: new RegExp(member.email) })).toHaveCount(0);

    // 開いたままの画面で操作すると、グループが見つからない画面になる
    void answerNextDialog(openPage, true);
    await section(openPage, "利用者用の入口")
      .getByRole("button", { name: "コードを再発行する" })
      .click();
    await expect(openPage.getByRole("heading", { name: "ページが見つかりません" })).toBeVisible();
    await expect(openPage.getByText("ひだまり")).toHaveCount(0);

    const memberPage = await member.context.newPage();
    const response = await memberPage.goto(`/admin/groups/${group.id}`);
    expect(response?.status()).toBe(404);
    await member.context.close();
  });

  test("自分でグループを抜けられる。最後のオーナーは抜けられず、理由を表示する", async ({
    page,
    context,
    browser,
  }) => {
    await registerAdmin(context);
    const group = await createGroup(context, "ひだまり");
    const member = await addMember(browser, context, group.id);

    // 最後のオーナーは抜けられない
    await page.goto(`/admin/groups/${group.id}/members`);
    const ownerRow = page.getByRole("row", { name: /\(自分\)/ });
    const asked = answerNextDialog(page, true);
    await ownerRow.getByRole("button", { name: "グループを抜ける" }).click();
    expect(await asked).toContain("抜けますか");
    await expect(ownerRow.getByRole("alert")).toHaveText("グループには1名以上のオーナーが必要です");

    // メンバーは抜けられ、トップへ戻ってグループが一覧から消える
    const memberPage = await member.context.newPage();
    await memberPage.goto(`/admin/groups/${group.id}/members`);
    const leave = answerNextDialog(memberPage, true);
    await memberPage
      .getByRole("row", { name: /\(自分\)/ })
      .getByRole("button", { name: "グループを抜ける" })
      .click();
    await leave;
    await expect(memberPage).toHaveURL(/\/admin$/);
    await expect(memberPage.getByRole("link", { name: "ひだまり" })).toHaveCount(0);
    await member.context.close();
  });

  test("開いている間にオーナー権限を取り消されたら、次の操作でオーナー用のボタンが消える", async ({
    page,
    context,
    browser,
  }) => {
    const { email: ownerEmail } = await registerAdmin(context);
    const group = await createGroup(context);
    const member = await addMember(browser, context, group.id);
    const members = (await (
      await context.request.get(`/api/groups/${group.id}/members`)
    ).json()) as { admin_id: string; email: string }[];
    const idOf = (email: string) => members.find((m) => m.email === email)!.admin_id;
    const rolePath = (email: string) => `/api/groups/${group.id}/members/${idOf(email)}/role`;
    expect(
      (await context.request.put(rolePath(member.email), { data: { role: "owner" } })).status(),
    ).toBe(200);

    await page.goto(`/admin/groups/${group.id}/members`);
    const memberRow = page.getByRole("row", { name: new RegExp(member.email) });
    await expect(memberRow.getByRole("button", { name: /オーナー権限を取り消す/ })).toBeVisible();

    // 画面を開いている間に、もう1人のオーナーが自分の権限を取り消す
    expect(
      (await member.context.request.put(rolePath(ownerEmail), { data: { role: "member" } })).status(),
    ).toBe(200);
    await member.context.close();

    await memberRow.getByRole("button", { name: /オーナー権限を取り消す/ }).click();
    await expect(page.getByRole("button", { name: /オーナー/ })).toHaveCount(0);
    await expect(page.getByRole("row", { name: /\(自分\)/ })).toContainText("メンバー");
  });

  test("オーナーが2名いれば、自分の権限を取り消せる", async ({ page, context, browser }) => {
    await registerAdmin(context);
    const group = await createGroup(context);
    const member = await addMember(browser, context, group.id);
    const members = (await (
      await context.request.get(`/api/groups/${group.id}/members`)
    ).json()) as { admin_id: string; email: string }[];
    const memberId = members.find((m) => m.email === member.email)!.admin_id;
    const granted = await context.request.put(
      `/api/groups/${group.id}/members/${memberId}/role`,
      { data: { role: "owner" } },
    );
    expect(granted.status()).toBe(200);
    await member.context.close();

    await page.goto(`/admin/groups/${group.id}/members`);
    await page
      .getByRole("row", { name: /\(自分\)/ })
      .getByRole("button", { name: "オーナー権限を取り消す" })
      .click();

    // 取り消した後は、メンバーとして所属が続き、一覧は見えるが操作のボタンは消える
    await expect(page.getByRole("row", { name: /\(自分\)/ })).toContainText("メンバー");
    await expect(page.getByRole("button", { name: /オーナー/ })).toHaveCount(0);
    await page.goto(`/admin/groups/${group.id}`);
    await expect(page.getByRole("heading", { name: "利用者" })).toBeVisible();
  });
});
