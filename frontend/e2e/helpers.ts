import { randomUUID } from "node:crypto";

import { expect, test, type Browser, type BrowserContext } from "@playwright/test";

/**
 * 画面の試験の補助関数。
 *
 * 準備は API で行い、試験したい画面の操作だけをブラウザで行う。
 * `context.request` はブラウザのコンテキストと Cookie を共有するので、API で登録した
 * 管理者のまま画面を開ける。
 */

export const PASSWORD = "password123";

/** 試験の間で重ならないメールアドレスを作る。 */
export function uniqueEmail(): string {
  return `e2e-${randomUUID()}@example.com`;
}

/** 試験の間で重ならない利用者名を作る(20文字以内)。 */
export function uniqueName(prefix = "さくら"): string {
  return `${prefix}${randomUUID().slice(0, 8)}`;
}

/**
 * 利用者の端末とは別の人(管理者や、もう1台の端末)を表すコンテキストを作る。
 *
 * 自分で作るコンテキストには設定の `baseURL` が引き継がれないので、ここで渡す。
 */
export async function newContext(browser: Browser): Promise<BrowserContext> {
  return browser.newContext({ baseURL: test.info().project.use.baseURL, locale: "ja-JP" });
}

export type Group = { id: string; name: string; role: string };

export type Entries = {
  resident: {
    url: string;
    prefilled_url: string | null;
    code: string | null;
    status: string;
    disabled_reason: string | null;
  };
  admin?: {
    url: string;
    code: string | null;
    status: string;
    expires_at: string | null;
    disabled_reason: string | null;
  };
};

/** 管理者を登録し、そのコンテキストをログイン状態にする。 */
export async function registerAdmin(
  context: BrowserContext,
  email = uniqueEmail(),
): Promise<{ email: string; password: string }> {
  const response = await context.request.post("/api/auth/register", {
    data: { email, password: PASSWORD },
  });
  expect(response.status(), await response.text()).toBe(201);
  return { email, password: PASSWORD };
}

/** ログイン中の管理者でグループを作る。 */
export async function createGroup(context: BrowserContext, name = "ひだまり"): Promise<Group> {
  const response = await context.request.post("/api/groups", { data: { name } });
  expect(response.status(), await response.text()).toBe(201);
  return (await response.json()) as Group;
}

/** グループの入口とコードを取得する。 */
export async function getEntries(context: BrowserContext, groupId: string): Promise<Entries> {
  const response = await context.request.get(`/api/groups/${groupId}/entries`);
  expect(response.status(), await response.text()).toBe(200);
  return (await response.json()) as Entries;
}

/** 入口の URL から、アプリ内のパス(`/e/<token>` など)を取り出す。 */
export function pathOf(url: string): string {
  const parsed = new URL(url);
  return parsed.pathname + parsed.search;
}

/** 入口のトークンを取り出す。URL でもアプリ内のパスでもよい。 */
export function tokenOf(url: string): string {
  return new URL(url, "http://kikumimi.invalid").pathname.split("/").pop() ?? "";
}

/** 管理者とグループを用意し、利用者用の入口を返す。 */
export async function setupGroup(
  context: BrowserContext,
): Promise<{ email: string; group: Group; entries: Entries }> {
  const { email } = await registerAdmin(context);
  const group = await createGroup(context);
  const entries = await getEntries(context, group.id);
  return { email, group, entries };
}

/** 利用者として API で登録する。端末の Cookie はそのコンテキストに保存される。 */
export async function startResident(
  context: BrowserContext,
  entryUrl: string,
  name: string,
  code: string,
): Promise<number> {
  const response = await context.request.post(`/api/entries/${tokenOf(entryUrl)}/resident`, {
    data: { name, code },
  });
  return response.status();
}
