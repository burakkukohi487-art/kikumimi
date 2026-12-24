import { randomUUID } from "node:crypto";

import { expect, test, type BrowserContext, type Page } from "@playwright/test";

import { setupGroupWithResident } from "./helpers";

/**
 * 利用者が職員に要望を伝える(005 US2。FR-007、FR-008、FR-012、FR-027、SC-002)。
 *
 * 利用者の端末と管理者を、別々のコンテキストで表す。
 */

const CATEGORIES = [
  "話を聞いてほしい",
  "飲み物がほしい",
  "部屋が暑い・寒い",
  "体のことで相談したい",
  "そのほか",
];

// お礼の画面は数秒で /home に戻るので、その分を待つ
const AUTO_RETURN = { timeout: 15_000 };

type Scene = Awaited<ReturnType<typeof setupGroupWithResident>>;

async function openHome(scene: Scene): Promise<Page> {
  const page = await scene.firstDevice.newPage();
  await page.goto("/home");
  await expect(page.getByRole("heading", { name: new RegExp(scene.name) })).toBeVisible();
  return page;
}

/** 管理者として、未対応の要望の一覧を API で取得する。 */
async function openWishes(admin: BrowserContext, groupId: string): Promise<unknown[]> {
  const response = await admin.request.get(`/api/groups/${groupId}/wishes?status=open`);
  expect(response.status()).toBe(200);
  return ((await response.json()) as { items: unknown[] }).items;
}

test("「おねがい」から文なしで3回の操作で送れ、/home と管理画面に出る", async ({ browser }) => {
  const scene = await setupGroupWithResident(browser);
  const page = await openHome(scene);

  // 1回目: 「おねがい」
  await page.getByRole("link", { name: "おねがい" }).click();
  await expect(page).toHaveURL(/\/wish$/);
  // 5つの項目が、それぞれ大きなボタンで出る(FR-008)
  for (const label of CATEGORIES) {
    await expect(page.getByRole("button", { name: label, exact: true })).toBeVisible();
  }

  // 2回目: 項目を選ぶと、確かめる画面になる
  await page.getByRole("button", { name: "飲み物がほしい", exact: true }).click();
  await expect(page.getByRole("heading", { name: "飲み物がほしい" })).toBeVisible();
  await expect(page.getByLabel("ひとこと")).toHaveValue("");

  // 3回目: 「これでおくる」
  await page.getByRole("button", { name: "これでおくる" }).click();
  await expect(page.getByText("職員さんに伝えました")).toBeVisible();

  // お礼の後は、操作しなくても /home に戻り、送った要望と状態が出る(FR-027)
  await expect(page).toHaveURL(/\/home$/, AUTO_RETURN);
  const recent = page.getByRole("region", { name: "おくったおねがい" });
  await expect(recent.getByText("飲み物がほしい")).toBeVisible();
  await expect(recent.getByText("職員さんに届いています")).toBeVisible();

  // 管理画面の通知から、要望の画面を開ける
  const adminPage = await scene.admin.newPage();
  await adminPage.goto(`/admin/groups/${scene.group.id}`);
  const notice = adminPage.getByRole("status", { name: "お知らせ" });
  await expect(notice).toContainText("未対応のおねがいが 1 件あります");
  await notice.getByRole("link", { name: "おねがいを見る" }).click();
  await expect(adminPage).toHaveURL(new RegExp(`/admin/groups/${scene.group.id}/wishes$`));
  const open = adminPage.getByRole("region", { name: "未対応のおねがい" });
  const row = open.getByRole("row").filter({ hasText: scene.name });
  await expect(row).toHaveCount(1);
  await expect(row).toContainText("飲み物がほしい");
  // 送った日時を日本時間で出す
  await expect(row).toContainText(/\d{1,2}\/\d{1,2} \d{2}:\d{2}/);

  await scene.admin.close();
  await scene.firstDevice.close();
});

test("短い文を添えて送ると、/home と管理画面に文が出る", async ({ browser }) => {
  const scene = await setupGroupWithResident(browser);
  const page = await openHome(scene);

  await page.getByRole("link", { name: "おねがい" }).click();
  await page.getByRole("button", { name: "部屋が暑い・寒い", exact: true }).click();
  await page.getByLabel("ひとこと").fill("すこし寒いです");
  await expect(page.getByText("あと 93 文字")).toBeVisible();
  await page.getByRole("button", { name: "これでおくる" }).click();
  await expect(page.getByText("職員さんに伝えました")).toBeVisible();
  // 「もどる」ですぐに /home へ戻れる
  await page.getByRole("button", { name: "もどる" }).click();
  await expect(page).toHaveURL(/\/home$/);

  const recent = page.getByRole("region", { name: "おくったおねがい" });
  await expect(recent.getByText("すこし寒いです")).toBeVisible();

  const adminPage = await scene.admin.newPage();
  await adminPage.goto(`/admin/groups/${scene.group.id}/wishes`);
  const row = adminPage
    .getByRole("region", { name: "未対応のおねがい" })
    .getByRole("row")
    .filter({ hasText: scene.name });
  await expect(row).toContainText("部屋が暑い・寒い");
  await expect(row).toContainText("すこし寒いです");

  await scene.admin.close();
  await scene.firstDevice.close();
});

test("「やめる」では何も送らずに /home に戻る", async ({ browser }) => {
  const scene = await setupGroupWithResident(browser);
  const page = await openHome(scene);

  // 項目を選ぶ画面で「やめる」
  await page.getByRole("link", { name: "おねがい" }).click();
  await page.getByRole("button", { name: "やめる" }).click();
  await expect(page).toHaveURL(/\/home$/);

  // 確かめる画面で、文を書いてから「やめる」
  await page.getByRole("link", { name: "おねがい" }).click();
  await page.getByRole("button", { name: "そのほか", exact: true }).click();
  await page.getByLabel("ひとこと").fill("やっぱりいいです");
  await page.getByRole("button", { name: "やめる" }).click();
  await expect(page).toHaveURL(/\/home$/);

  await expect(page.getByRole("region", { name: "おくったおねがい" })).toHaveCount(0);
  expect(await openWishes(scene.admin, scene.group.id)).toEqual([]);
  await scene.admin.close();
  await scene.firstDevice.close();
});

test("確かめる画面の「もどる」で、項目を選び直せる", async ({ browser }) => {
  const scene = await setupGroupWithResident(browser);
  const page = await openHome(scene);

  await page.getByRole("link", { name: "おねがい" }).click();
  await page.getByRole("button", { name: "話を聞いてほしい", exact: true }).click();
  await page.getByRole("button", { name: "もどる" }).click();
  await page.getByRole("button", { name: "体のことで相談したい", exact: true }).click();
  await expect(page.getByRole("heading", { name: "体のことで相談したい" })).toBeVisible();
  await page.getByRole("button", { name: "これでおくる" }).click();
  await expect(page.getByText("職員さんに伝えました")).toBeVisible();

  const items = (await openWishes(scene.admin, scene.group.id)) as { category: string }[];
  expect(items.map((item) => item.category)).toEqual(["health"]);
  await scene.admin.close();
  await scene.firstDevice.close();
});

test("項目や「もどる」を素早く2回押しても、選んでいない項目を送らない", async ({ browser }) => {
  // 反応がないと思って2回押すことがある。2回目が次の画面の同じ位置のボタン(「これでおくる」や
  // 項目)に当たっても、送ったり選び直したりしたことにしない
  const scene = await setupGroupWithResident(browser);
  const page = await scene.firstDevice.newPage();

  for (const label of CATEGORIES) {
    await page.goto("/wish");
    await page.getByRole("button", { name: label, exact: true }).dblclick();
    await expect(page.getByRole("heading", { name: label })).toBeVisible();
    await expect(page.getByText("職員さんに伝えました")).toHaveCount(0);
  }

  await page.getByRole("button", { name: "もどる" }).dblclick();
  await expect(page.getByRole("heading", { name: "おねがいを、えらんでください" })).toBeVisible();

  expect(await openWishes(scene.admin, scene.group.id)).toEqual([]);
  await scene.admin.close();
  await scene.firstDevice.close();
});

test("送信に失敗しても文が残り、送り直すと1件だけ届く", async ({ browser }) => {
  const scene = await setupGroupWithResident(browser);
  const page = await openHome(scene);

  await page.getByRole("link", { name: "おねがい" }).click();
  await page.getByRole("button", { name: "飲み物がほしい", exact: true }).click();
  await page.getByLabel("ひとこと").fill("お茶がいいです");

  // 1回目の送信は、サーバーに届いて保存された後で応答だけが途切れたことにする。
  // 送り直しても、同じ送信として1件にまとまることを確かめる(FR-019)
  let failed = false;
  await page.route("**/api/device/wishes", async (route) => {
    if (failed) {
      await route.continue();
      return;
    }
    failed = true;
    await route.fetch();
    await route.abort();
  });
  await page.getByRole("button", { name: "これでおくる" }).click();
  await expect(page.locator("main").getByRole("alert")).toHaveText(
    "うまくおくれませんでした。もう一度おしてみてください",
  );
  await expect(page.getByLabel("ひとこと")).toHaveValue("お茶がいいです");

  await page.getByRole("button", { name: "これでおくる" }).click();
  await expect(page.getByText("職員さんに伝えました")).toBeVisible();
  const items = (await openWishes(scene.admin, scene.group.id)) as { note: string }[];
  expect(items.map((item) => item.note)).toEqual(["お茶がいいです"]);
  await scene.admin.close();
  await scene.firstDevice.close();
});

test("送信に失敗した後で項目を選び直して送ると、選び直した要望も届く", async ({ browser }) => {
  const scene = await setupGroupWithResident(browser);
  const page = await openHome(scene);
  await page.getByRole("link", { name: "おねがい" }).click();
  await page.getByRole("button", { name: "飲み物がほしい", exact: true }).click();

  // 1回目は保存された後で応答だけが途切れる。画面からは、届いたかどうかが分からない
  await page.route(
    "**/api/device/wishes",
    async (route) => {
      await route.fetch();
      await route.abort();
    },
    { times: 1 },
  );
  await page.getByRole("button", { name: "これでおくる" }).click();
  const alert = page.locator("main").getByRole("alert");
  await expect(alert).toBeVisible();

  // 別の項目は別の要望なので、再送として捨てられてはいけない。前の失敗の案内も残さない
  await page.getByRole("button", { name: "もどる" }).click();
  await page.getByRole("button", { name: "話を聞いてほしい", exact: true }).click();
  await expect(page.getByRole("heading", { name: "話を聞いてほしい" })).toBeVisible();
  await expect.soft(alert).toHaveCount(0);
  await page.getByRole("button", { name: "これでおくる" }).click();
  await expect(page.getByText("職員さんに伝えました")).toBeVisible();

  const items = (await openWishes(scene.admin, scene.group.id)) as { category: string }[];
  expect(items.map((item) => item.category).sort()).toEqual(["drink", "talk"]);
  await scene.admin.close();
  await scene.firstDevice.close();
});

test("管理画面の要望は50件ずつ出し、「さらに表示」で続きを読み込む", async ({ browser }) => {
  const scene = await setupGroupWithResident(browser);
  for (let i = 0; i < 51; i += 1) {
    const response = await scene.firstDevice.request.post("/api/device/wishes", {
      data: { submission_id: randomUUID(), category: "talk", note: `${i + 1}番目` },
    });
    expect(response.status()).toBe(201);
  }

  const adminPage = await scene.admin.newPage();
  await adminPage.goto(`/admin/groups/${scene.group.id}/wishes`);
  const open = adminPage.getByRole("region", { name: "未対応のおねがい" });
  const rows = open.getByRole("row").filter({ hasText: scene.name });
  await expect(rows).toHaveCount(50);

  // 同じ秒に送ったものは ID の順に並ぶので、どれが続きになるかは決めず、重複も抜けも
  // なく51件がそろうことを確かめる
  await open.getByRole("button", { name: "さらに表示" }).click();
  await expect(rows).toHaveCount(51);
  const notes = await rows.evaluateAll((elements) =>
    elements.map((element) => element.textContent?.match(/(\d+)番目/)?.[1]),
  );
  expect(new Set(notes).size).toBe(51);
  await expect(open.getByRole("button", { name: "さらに表示" })).toHaveCount(0);
  await scene.admin.close();
  await scene.firstDevice.close();
});
