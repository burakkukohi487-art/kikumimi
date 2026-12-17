import { expect, test, type Browser, type Page } from "@playwright/test";

import {
  decideNameRequests,
  newContext,
  pathOf,
  setupGroup,
  setupGroupWithResident,
  startResident,
} from "./helpers";

/**
 * 利用者画面の見やすさと押しやすさ(FR-022、FR-023)。
 *
 * 基準は plan.md の「利用者画面の基準」: 本文24px以上、ボタンの高さ64px以上、
 * 1画面の主な操作は1つ。CSS の指定ではなく、ブラウザが実際に描いた寸法で確かめる。
 * タブレットの画面幅は、設定の tablet プロジェクトで確かめる。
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
  let measured = await measure(page);
  expectReadable(measured);
  // 主な操作は会話を始める「おはなしする」だけ(002)。切り替えは目立たせない(FR-021)
  expect(measured.primaryCount).toBe(1);
  expect(measured.inputCount).toBe(0);

  await page.getByRole("button", { name: "利用者を切り替える" }).click();
  await expect(page.getByRole("button", { name: "このまま使う" })).toBeVisible();
  measured = await measure(page);
  expectReadable(measured);
  // 押し間違えても登録が消えないよう、主な操作は「このまま使う」だけにする
  expect(measured.primaryCount).toBe(1);
});

test("会話(/chat)", async ({ page, context, browser }) => {
  const entry = await prepareEntry(browser);
  const name = `${"W".repeat(12)}${Date.now().toString().slice(-8)}`;
  expect(await startResident(context, entry.path, name, entry.code)).toBe(201);
  await page.goto("/chat");
  await expect(page.getByText(`${name}さん、こんにちは。`)).toBeVisible();
  // 長い発言と返事があっても、横にはみ出さない
  await page.getByRole("textbox", { name: "お話しすること" }).fill("あ".repeat(200));
  await page.getByRole("button", { name: "おくる" }).click();
  await expect(page.locator(".chat-bubble.ai")).toHaveCount(2);
  await page.getByRole("textbox", { name: "お話しすること" }).fill("い".repeat(185));

  const measured = await measure(page);
  expectReadable(measured);
  // 主な操作は「おくる」だけ。入力欄は1つ
  expect(measured.primaryCount).toBe(1);
  expect(measured.inputCount).toBe(1);
});

test("会話(/chat)をスマホの画面幅で開く", async ({ browser }) => {
  const entry = await prepareEntry(browser);
  const context = await browser.newContext({
    baseURL: test.info().project.use.baseURL,
    locale: "ja-JP",
    viewport: { width: 390, height: 844 },
    hasTouch: true,
  });
  const name = `${"W".repeat(12)}${Date.now().toString().slice(-8)}`;
  expect(await startResident(context, entry.path, name, entry.code)).toBe(201);
  const page = await context.newPage();
  await page.goto("/chat");
  await expect(page.getByText(`${name}さん、こんにちは。`)).toBeVisible();

  const measured = await measure(page);
  expectReadable(measured);
  await context.close();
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
