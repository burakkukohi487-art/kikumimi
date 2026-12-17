import { expect, test, type BrowserContext, type Page } from "@playwright/test";

import { setupGroupWithResident } from "./helpers";

/**
 * 利用者が今日の体調を記録する(005 US1、SC-001、FR-018)。
 *
 * 保存されたかは、管理者の通知の数で確かめる。二重の送信や日付の境目は backend の試験で扱う。
 */

const SENT = "ありがとうございました。きょうの体調をおくりました";
const NOTIFIED = "職員さんにお知らせしました";
const CHECKED_TODAY = "きょうの体調は、おくってあります";
const FAILED = "うまくおくれませんでした。もう一度おしてみてください";

type Scene = Awaited<ReturnType<typeof setupGroupWithResident>>;

let scene: Scene;
let page: Page;

test.beforeEach(async ({ browser }) => {
  scene = await setupGroupWithResident(browser);
  page = await scene.firstDevice.newPage();
});

test.afterEach(async () => {
  await scene.admin.close();
  await scene.firstDevice.close();
});

/** 管理者の通知から、未確認の記録の数と、そのうちマイナスの答えを含むものの数を取る。 */
async function unconfirmed(admin: BrowserContext, groupId: string): Promise<[number, number]> {
  const response = await admin.request.get(`/api/groups/${groupId}/notifications`);
  expect(response.status()).toBe(200);
  const body = (await response.json()) as {
    unconfirmed_health_checks: number;
    unconfirmed_negative_health_checks: number;
  };
  return [body.unconfirmed_health_checks, body.unconfirmed_negative_health_checks];
}

function question(text: string) {
  return page.getByRole("heading", { name: text });
}

function choice(text: string) {
  return page.getByRole("button", { name: text, exact: true });
}

const NOTE_LABEL = "ほかに伝えたいこと";

test("既定の3問に答えて送ると、/home に送ったことが出る(5回の操作)", async () => {
  await page.goto("/home");
  await expect(page.getByText(CHECKED_TODAY)).toHaveCount(0);

  // SC-001: 「きょうの体調」から送るまでの操作を数える
  let operations = 0;
  await page.getByRole("link", { name: "きょうの体調" }).click();
  operations++;

  // 1画面に1問ずつ出る
  await expect(question("体の調子")).toBeVisible();
  await expect(question("よく眠れましたか")).toHaveCount(0);
  await expect(choice("げんき")).toBeVisible();
  await expect(choice("ふつう")).toBeVisible();
  await expect(choice("つらい")).toBeVisible();
  // 1問目には「もどる」がない
  await expect(page.getByRole("button", { name: "もどる" })).toHaveCount(0);
  await choice("げんき").click();
  operations++;

  await expect(question("よく眠れましたか")).toBeVisible();
  await choice("よく眠れた").click();
  operations++;

  await expect(question("食欲はありますか")).toBeVisible();
  await choice("ある").click();
  operations++;

  // 全問の後に、自由記入の欄と「これでおくる」
  await expect(page.getByLabel(NOTE_LABEL)).toBeVisible();
  await page.getByRole("button", { name: "これでおくる" }).click();
  operations++;

  await expect(page.getByText(SENT)).toBeVisible();
  // マイナスの答えがなければ、お知らせの文は出さない
  await expect(page.getByText(NOTIFIED)).toHaveCount(0);
  expect(operations).toBeLessThanOrEqual(5);
  expect(await unconfirmed(scene.admin, scene.group.id)).toEqual([1, 0]);

  await page.getByRole("button", { name: "もどる" }).click();
  await expect(page).toHaveURL(/\/home$/);
  await expect(page.getByText(CHECKED_TODAY)).toBeVisible();
});

test("マイナスの答えと自由記入を送ると、職員に知らせたことが出て /home に戻る", async () => {
  await page.goto("/health");
  await choice("つらい").click();
  await choice("ふつう").click();
  await choice("ある").click();
  await page.getByLabel(NOTE_LABEL).fill("腰が痛いです");
  await page.getByRole("button", { name: "これでおくる" }).click();

  await expect(page.getByText(SENT)).toBeVisible();
  await expect(page.getByText(NOTIFIED)).toBeVisible();
  expect(await unconfirmed(scene.admin, scene.group.id)).toEqual([1, 1]);

  // 何もしなくても、数秒で /home に戻る
  await expect(page).toHaveURL(/\/home$/, { timeout: 15_000 });
  await expect(page.getByText(CHECKED_TODAY)).toBeVisible();
});

test("「もどる」で前の答えが選ばれた状態で戻る", async () => {
  await page.goto("/health");
  await choice("げんき").click();
  await expect(question("よく眠れましたか")).toBeVisible();

  await page.getByRole("button", { name: "もどる" }).click();
  await expect(question("体の調子")).toBeVisible();
  await expect(choice("げんき")).toHaveAttribute("aria-pressed", "true");
  await expect(choice("つらい")).toHaveAttribute("aria-pressed", "false");

  // 答えを選び直すと、次の質問へ進む
  await choice("つらい").click();
  await choice("眠れなかった").click();
  await choice("ない").click();
  await expect(page.getByLabel(NOTE_LABEL)).toBeVisible();

  // 自由記入の画面から戻ると、最後の質問の答えが選ばれている
  await page.getByRole("button", { name: "もどる" }).click();
  await expect(question("食欲はありますか")).toBeVisible();
  await expect(choice("ない")).toHaveAttribute("aria-pressed", "true");
});

test("答えや「もどる」を素早く2回押しても、次の質問まで進んだり戻ったりしない", async () => {
  // 反応がないと思って2回押すことがある。次の画面の同じ位置のボタンを押したことにしない
  await page.goto("/health");
  await choice("げんき").dblclick();
  await expect(question("よく眠れましたか")).toBeVisible();
  for (const text of ["よく眠れた", "ふつう", "眠れなかった"]) {
    await expect(choice(text)).toHaveAttribute("aria-pressed", "false");
  }

  await choice("よく眠れた").click();
  await expect(question("食欲はありますか")).toBeVisible();
  await page.getByRole("button", { name: "もどる" }).dblclick();
  await expect(question("よく眠れましたか")).toBeVisible();
});

test("2問目の「もどる」を素早く2回押しても、「やめる」にならない", async () => {
  // 1問目には「もどる」がないので、2問目の「もどる」の位置に「やめる」が来る。
  // 2回目が「やめる」に当たって、答えを捨てて /home に戻ってはいけない
  await page.goto("/health");
  await choice("げんき").click();
  await expect(question("よく眠れましたか")).toBeVisible();
  await page.getByRole("button", { name: "もどる" }).dblclick();
  await expect(question("体の調子")).toBeVisible();
  // 「やめる」の移動は非同期なので、すぐに URL を見るだけでは見逃す。少し待ってから確かめる
  await page.waitForTimeout(500);
  await expect(page).toHaveURL(/\/health$/);
  await expect(choice("げんき")).toHaveAttribute("aria-pressed", "true");
});

test("「やめる」では何も保存しない", async () => {
  await page.goto("/home");
  await page.getByRole("link", { name: "きょうの体調" }).click();
  await choice("つらい").click();
  await page.getByRole("button", { name: "やめる" }).click();

  await expect(page).toHaveURL(/\/home$/);
  await expect(page.getByText(CHECKED_TODAY)).toHaveCount(0);
  expect(await unconfirmed(scene.admin, scene.group.id)).toEqual([0, 0]);

  // 自由記入の画面でやめても保存しない
  await page.goto("/health");
  await choice("げんき").click();
  await choice("ふつう").click();
  await choice("ある").click();
  await page.getByLabel(NOTE_LABEL).fill("とちゅうまで");
  await page.getByRole("button", { name: "やめる" }).click();
  await expect(page).toHaveURL(/\/home$/);
  expect(await unconfirmed(scene.admin, scene.group.id)).toEqual([0, 0]);
});

test("送信中は押せず、失敗しても答えと文が残り、送り直しても1件だけ保存する", async () => {
  await page.goto("/health");
  await choice("つらい").click();
  await choice("ふつう").click();
  await choice("ある").click();
  await page.getByLabel(NOTE_LABEL).fill("きのうは孫が来ました");

  // 1回目は、サーバーに届いて保存されたのに、応答が端末に届かなかった状態にする(FR-018)
  let release!: () => void;
  const held = new Promise<void>((resolve) => (release = resolve));
  let calls = 0;
  await page.route("**/api/device/health-checks", async (route) => {
    calls++;
    if (calls > 1) {
      await route.continue();
      return;
    }
    await held;
    await route.fetch();
    await route.abort("failed");
  });

  const send = page.getByRole("button", { name: "これでおくる" });
  await send.click();
  // 送信中は押せない。「やめる」も押せない(やめたつもりで保存されるのを防ぐ)
  await expect(send).toBeDisabled();
  await expect(page.getByRole("button", { name: "やめる" })).toBeDisabled();
  release();

  await expect(page.getByText(FAILED)).toBeVisible();
  await expect(page.getByLabel(NOTE_LABEL)).toHaveValue("きのうは孫が来ました");
  await expect(send).toBeEnabled();
  expect(await unconfirmed(scene.admin, scene.group.id)).toEqual([1, 1]);

  // 同じ送信として送り直すので、2件目は保存されない
  await send.click();
  await expect(page.getByText(SENT)).toBeVisible();
  await expect(page.getByText(NOTIFIED)).toBeVisible();
  expect(calls).toBe(2);
  expect(await unconfirmed(scene.admin, scene.group.id)).toEqual([1, 1]);
});

test("送った記録の数が、管理画面の通知に出る", async () => {
  await page.goto("/health");
  await choice("つらい").click();
  await choice("ふつう").click();
  await choice("ある").click();
  await page.getByRole("button", { name: "これでおくる" }).click();
  await expect(page.getByText(SENT)).toBeVisible();

  await page.goto("/health");
  await choice("げんき").click();
  await choice("ふつう").click();
  await choice("ある").click();
  await page.getByRole("button", { name: "これでおくる" }).click();
  await expect(page.getByText(SENT)).toBeVisible();

  const adminPage = await scene.admin.newPage();
  await adminPage.goto(`/admin/groups/${scene.group.id}`);
  const notice = adminPage.getByRole("status", { name: "お知らせ" });
  await expect(notice).toContainText("未確認の体調の記録が 2 件あります");
  await expect(notice).toContainText("うちマイナスの答えを含むもの 1 件");
});

test("自由記入は200文字まで入力でき、残りの文字数が出る", async () => {
  await page.goto("/health");
  await choice("げんき").click();
  await choice("ふつう").click();
  await choice("ある").click();

  const note = page.getByLabel(NOTE_LABEL);
  await expect(page.getByText("あと 200 文字")).toBeVisible();
  await note.fill("あ".repeat(205));
  await expect(note).toHaveValue("あ".repeat(200));
  await expect(page.getByText("あと 0 文字")).toBeVisible();
  await page.getByRole("button", { name: "これでおくる" }).click();
  await expect(page.getByText(SENT)).toBeVisible();
});
