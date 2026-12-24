import { expect, test, type Browser, type Page } from "@playwright/test";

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
 * 利用者画面の見やすさと押しやすさ(FR-022、FR-023、005 FR-017)。
 *
 * 基準は plan.md の「利用者画面の基準」: 本文24px以上、ボタンの高さ64px以上、
 * 1画面の主な操作は1つ。CSS の指定ではなく、ブラウザが実際に描いた寸法で確かめる。
 * スマホの画面幅は、設定の mobile プロジェクトで確かめる。
 */

const MIN_FONT_PX = 24;
const MIN_CONTROL_PX = 64;

type Measured = {
  smallText: string[];
  shortControls: string[];
  overflowing: string[];
  primaryCount: number;
  inputCount: number;
};

async function measure(page: Page): Promise<Measured> {
  return page.evaluate(
    ({ minFont, minControl }) => {
      const main = document.querySelector("main");
      if (!main) {
        throw new Error("main がない");
      }
      const visible = (el: Element) => {
        const style = getComputedStyle(el);
        const rect = el.getBoundingClientRect();
        return style.display !== "none" && style.visibility !== "hidden" && rect.width > 0;
      };
      const describe = (el: Element) =>
        `<${el.tagName.toLowerCase()}> ${(el.textContent ?? "").trim().slice(0, 20)}`;

      const smallText: string[] = [];
      const walker = document.createTreeWalker(main, NodeFilter.SHOW_TEXT);
      while (walker.nextNode()) {
        const parent = walker.currentNode.parentElement;
        if (!parent || !walker.currentNode.textContent?.trim() || !visible(parent)) {
          continue;
        }
        const size = parseFloat(getComputedStyle(parent).fontSize);
        if (size < minFont) {
          smallText.push(`${describe(parent)} (${size}px)`);
        }
      }

      const controls = [...main.querySelectorAll("button, input, select, textarea, a")].filter(
        visible,
      );
      const shortControls: string[] = [];
      for (const el of controls) {
        const height = el.getBoundingClientRect().height;
        // 入力欄は、入力した文字の大きさも確かめる
        const size = parseFloat(getComputedStyle(el).fontSize);
        if (height < minControl || size < minFont) {
          shortControls.push(`${describe(el)} (高さ ${height}px、文字 ${size}px)`);
        }
      }

      const overflowing = [...main.querySelectorAll("*")]
        .filter(visible)
        .filter((el) => {
          const rect = el.getBoundingClientRect();
          return rect.right > window.innerWidth + 0.5 || rect.left < -0.5;
        })
        .map(describe);

      return {
        smallText,
        shortControls,
        overflowing,
        primaryCount: main.querySelectorAll(".resident-primary").length,
        inputCount: main.querySelectorAll("input, select, textarea").length,
      };
    },
    { minFont: MIN_FONT_PX, minControl: MIN_CONTROL_PX },
  );
}

function expectReadable(measured: Measured): void {
  expect(measured.smallText, "24px より小さい文字").toEqual([]);
  expect(measured.shortControls, "64px より低い、または文字の小さい操作").toEqual([]);
  expect(measured.overflowing, "画面の横にはみ出した要素").toEqual([]);
}

async function prepareEntry(browser: Browser): Promise<{ path: string; code: string }> {
  const admin = await newContext(browser);
  const { entries } = await setupGroup(admin);
  await admin.close();
  return { path: pathOf(entries.resident.url), code: entries.resident.code! };
}

test("入口の案内(/)", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("heading")).toBeVisible();

  const measured = await measure(page);
  expectReadable(measured);
  // 利用者がここで行う操作はない(職員に入口を確かめる)。入力欄も出さない
  expect(measured.primaryCount).toBe(0);
  expect(measured.inputCount).toBe(0);
});

test("利用開始の入力(/e/[token])", async ({ page, browser }) => {
  const entry = await prepareEntry(browser);
  await page.goto(entry.path);
  await expect(page.getByLabel("おなまえ")).toBeVisible();

  const measured = await measure(page);
  expectReadable(measured);
  expect(measured.primaryCount).toBe(1);
  // 入力欄はユーザー名とコードの2つのみ(FR-022)
  expect(measured.inputCount).toBe(2);
});

test("スクロールバーが出ても、画面が左右に揺れない", async ({ page }) => {
  await page.goto("/");
  // 試験の Chromium はスクロールバーの幅が0で、下の位置の比較だけでは揺れを再現できない。
  // 揺れを防ぐ指定そのものが効いていることを確かめる
  expect(
    await page.evaluate(() => getComputedStyle(document.documentElement).scrollbarGutter),
  ).toBe("stable");
  const main = page.locator("main");
  const before = (await main.boundingBox())!.x;

  // 内容を縦に長くして、スクロールバーが出る状態にする
  await page.evaluate(() => {
    const spacer = document.createElement("div");
    spacer.style.height = "3000px";
    document.body.append(spacer);
  });
  expect(await page.evaluate(() => document.documentElement.scrollHeight)).toBeGreaterThan(
    page.viewportSize()!.height,
  );

  expect((await main.boundingBox())!.x).toBe(before);
  const measured = await measure(page);
  expect(measured.overflowing, "画面の横にはみ出した要素").toEqual([]);
});

test("利用開始の入力でエラーを表示したとき", async ({ page, browser }) => {
  const entry = await prepareEntry(browser);
  await page.goto(entry.path);
  // 画面幅いっぱいの長さの入力でも、はみ出さない
  await page.getByLabel("おなまえ").fill("あ".repeat(20));
  await page.getByLabel("コード").fill("zzzzzz");
  await page.getByRole("button", { name: "はじめる" }).click();
  await expect(page.locator("main").getByRole("alert")).toBeVisible();

  const measured = await measure(page);
  expectReadable(measured);
  expect(measured.primaryCount).toBe(1);
  expect(measured.inputCount).toBe(2);
});

test("利用者画面(/home)と切り替えの確認", async ({ page, context, browser }) => {
  const entry = await prepareEntry(browser);
  // 20文字の名前でも、はみ出さない
  const name = `${"W".repeat(12)}${Date.now().toString().slice(-8)}`;
  expect(await startResident(context, entry.path, name, entry.code)).toBe(201);

  await page.goto("/home");
  await expect(page.getByRole("heading", { name: new RegExp(name) })).toBeVisible();
  // 005: 入口のメニュー(005 research R10)。今日の記録が済んだ案内も出した状態で確かめる
  await expect(page.getByRole("link", { name: "きょうの体調" })).toBeVisible();
  let measured = await measure(page);
  expectReadable(measured);
  // 切り替えは目立たせない(FR-021)。主な操作として置かない
  expect(measured.primaryCount).toBe(0);
  expect(measured.inputCount).toBe(0);

  await sendHealthCheck(page);
  await page.goto("/home");
  await expect(page.getByText("きょうの体調は、おくってあります")).toBeVisible();
  measured = await measure(page);
  expectReadable(measured);

  await page.getByRole("button", { name: "利用者を切り替える" }).click();
  await expect(page.getByRole("button", { name: "このまま使う" })).toBeVisible();
  measured = await measure(page);
  expectReadable(measured);
  // 押し間違えても登録が消えないよう、主な操作は「このまま使う」だけにする
  expect(measured.primaryCount).toBe(1);
});

/** 既定の3問に答えて、自由記入の画面まで進む。 */
async function answerAll(page: Page): Promise<void> {
  await page.goto("/health");
  for (const answer of ["げんき", "ふつう", "ある"]) {
    await page.getByRole("button", { name: answer, exact: true }).click();
  }
  await expect(page.getByRole("button", { name: "これでおくる" })).toBeVisible();
}

async function sendHealthCheck(page: Page): Promise<void> {
  await answerAll(page);
  await page.getByRole("button", { name: "これでおくる" }).click();
  await expect(page.getByText("きょうの体調をおくりました")).toBeVisible();
}

test("体調の記録(/health)の各段階", async ({ page, context, browser }) => {
  const entry = await prepareEntry(browser);
  expect(await startResident(context, entry.path, uniqueName(), entry.code)).toBe(201);

  // 質問の画面: 答えを選ぶことが主な操作。答えのボタンも基準の大きさにする
  await page.goto("/health");
  await expect(page.getByRole("heading", { name: "体の調子" })).toBeVisible();
  let measured = await measure(page);
  expectReadable(measured);
  expect(measured.primaryCount).toBe(0);
  expect(measured.inputCount).toBe(0);

  // 2問目からは「もどる」も出る。前の答えを選んだ状態でも確かめる
  await page.getByRole("button", { name: "げんき", exact: true }).click();
  await page.getByRole("button", { name: "もどる" }).click();
  await expect(page.getByRole("button", { name: "げんき", exact: true })).toHaveAttribute(
    "aria-pressed",
    "true",
  );
  measured = await measure(page);
  expectReadable(measured);

  // 自由記入の画面: 主な操作は「これでおくる」だけ。入力欄は自由記入の1つ
  await answerAll(page);
  measured = await measure(page);
  expectReadable(measured);
  expect(measured.primaryCount).toBe(1);
  expect(measured.inputCount).toBe(1);

  // 送信の失敗の案内を出した状態
  await page.route("**/api/device/health-checks", (route) => route.abort("failed"));
  await page.getByLabel("ほかに伝えたいこと").fill("あ".repeat(200));
  await page.getByRole("button", { name: "これでおくる" }).click();
  await expect(page.locator("main").getByRole("alert")).toBeVisible();
  measured = await measure(page);
  expectReadable(measured);
  expect(measured.primaryCount).toBe(1);
  await page.unroute("**/api/device/health-checks");

  // お礼の画面(マイナスの答えのお知らせつき)
  await page.goto("/health");
  for (const answer of ["つらい", "ふつう", "ある"]) {
    await page.getByRole("button", { name: answer, exact: true }).click();
  }
  await page.getByRole("button", { name: "これでおくる" }).click();
  await expect(page.getByText("職員さんにお知らせしました")).toBeVisible();
  measured = await measure(page);
  expectReadable(measured);
  expect(measured.primaryCount).toBe(1);
});

test("要望の画面(/wish)の各段階と、要望を送った後の /home", async ({
  page,
  context,
  browser,
}) => {
  const entry = await prepareEntry(browser);
  expect(await startResident(context, entry.path, uniqueName(), entry.code)).toBe(201);

  // 項目を選ぶ: 5つの項目が同じ大きさで並び、どれか1つを選ぶ
  await page.goto("/wish");
  await expect(page.getByRole("button", { name: "そのほか", exact: true })).toBeVisible();
  let measured = await measure(page);
  expectReadable(measured);
  expect(measured.primaryCount).toBe(0);
  expect(measured.inputCount).toBe(0);

  // 確かめる: 主な操作は「これでおくる」だけ。入力欄は短い文の1つ
  await page.getByRole("button", { name: "部屋が暑い・寒い", exact: true }).click();
  await page.getByLabel("ひとこと").fill("あ".repeat(100));
  measured = await measure(page);
  expectReadable(measured);
  expect(measured.primaryCount).toBe(1);
  expect(measured.inputCount).toBe(1);

  // お礼
  await page.getByRole("button", { name: "これでおくる" }).click();
  await expect(page.getByText("職員さんに伝えました")).toBeVisible();
  measured = await measure(page);
  expectReadable(measured);
  expect(measured.primaryCount).toBe(1);

  // 100文字の文を含む要望の一覧を出しても、読みやすさを保ち、はみ出さない
  await page.goto("/home");
  await expect(page.getByRole("region", { name: "おくったおねがい" })).toBeVisible();
  measured = await measure(page);
  expectReadable(measured);
  expect(measured.primaryCount).toBe(0);
});

test("確認待ち(/pending)", async ({ page, context, browser }) => {
  const scene = await setupGroupWithResident(browser);
  expect(await startResident(context, scene.entryPath, scene.name, scene.code)).toBe(202);

  await page.goto("/pending");
  await expect(page.getByText("職員さんが確認しています")).toBeVisible();
  const measured = await measure(page);
  expectReadable(measured);
  // 利用者は待つだけでよい。取り下げは目立たせない
  expect(measured.primaryCount).toBe(0);
  expect(measured.inputCount).toBe(0);
  await scene.admin.close();
  await scene.firstDevice.close();
});

test("却下の案内(/e/[token])", async ({ page, context, browser }) => {
  const scene = await setupGroupWithResident(browser);
  expect(await startResident(context, scene.entryPath, scene.name, scene.code)).toBe(202);
  expect(await decideNameRequests(scene.admin, scene.group.id, "reject")).toBe(1);

  await page.goto("/");
  await expect(page.getByText("同じお名前の方がいらっしゃるようです")).toBeVisible();
  const measured = await measure(page);
  expectReadable(measured);
  expect(measured.primaryCount).toBe(1);
  // 案内を出しても、入力欄はユーザー名とコードの2つのまま(FR-022)
  expect(measured.inputCount).toBe(2);
  await scene.admin.close();
  await scene.firstDevice.close();
});
