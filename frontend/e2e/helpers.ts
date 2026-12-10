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
  name = "しょくいん",
): Promise<{ email: string; password: string; name: string }> {
  const response = await context.request.post("/api/auth/register", {
    data: { name, email, password: PASSWORD },
  });
  expect(response.status(), await response.text()).toBe(201);
  return { email, password: PASSWORD, name };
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

/** オーナーとして、管理者用のコードを発行する。 */
export async function issueAdminCode(
  context: BrowserContext,
  groupId: string,
): Promise<{ url: string; code: string }> {
  const response = await context.request.post(`/api/groups/${groupId}/entries/admin/issue`);
  expect(response.status(), await response.text()).toBe(200);
  const body = (await response.json()) as { url: string; code: string };
  return { url: body.url, code: body.code };
}

/** ログイン中の管理者として、管理者用の入口から参加を申請する。 */
export async function applyToJoin(
  context: BrowserContext,
  entryUrl: string,
  code: string,
): Promise<number> {
  const response = await context.request.post(`/api/entries/${tokenOf(entryUrl)}/join`, {
    data: { code },
  });
  return response.status();
}

/** オーナーとして、未処理の参加申請をすべて承認する。 */
export async function approveAllJoinRequests(
  context: BrowserContext,
  groupId: string,
): Promise<void> {
  const base = `/api/groups/${groupId}/join-requests`;
  const list = await context.request.get(base);
  expect(list.status(), await list.text()).toBe(200);
  for (const request of (await list.json()) as { id: string }[]) {
    const response = await context.request.post(`${base}/${request.id}/approve`);
    expect(response.status(), await response.text()).toBe(200);
  }
}

/**
 * 別の管理者を登録し、グループのメンバーにする。
 *
 * @returns メンバーのコンテキストとメールアドレス。コンテキストは呼び出し側で閉じる。
 */
export async function addMember(
  browser: Browser,
  owner: BrowserContext,
  groupId: string,
): Promise<{ context: BrowserContext; email: string }> {
  const invite = await issueAdminCode(owner, groupId);
  const context = await newContext(browser);
  const { email } = await registerAdmin(context);
  expect(await applyToJoin(context, invite.url, invite.code)).toBe(202);
  await approveAllJoinRequests(owner, groupId);
  return { context, email };
}

/** 管理者として、未処理の同名の申請をすべて承認または却下する。処理した件数を返す。 */
export async function decideNameRequests(
  context: BrowserContext,
  groupId: string,
  action: "approve" | "reject",
): Promise<number> {
  const base = `/api/groups/${groupId}/name-requests`;
  const list = await context.request.get(base);
  expect(list.status(), await list.text()).toBe(200);
  const requests = (await list.json()) as { id: string }[];
  for (const request of requests) {
    const response = await context.request.post(`${base}/${request.id}/${action}`);
    expect(response.status(), await response.text()).toBe(200);
  }
  return requests.length;
}

/**
 * 管理者がグループを作り、1人の利用者が登録済みの状態にする。
 *
 * 同じ名前を別の端末から入力すると、同名の申請になる。
 * 管理者と、登録済みの利用者の端末のコンテキストは、呼び出し側で閉じる。
 */
export async function setupGroupWithResident(browser: Browser): Promise<{
  admin: BrowserContext;
  firstDevice: BrowserContext;
  group: Group;
  entryPath: string;
  code: string;
  name: string;
}> {
  const admin = await newContext(browser);
  const { group, entries } = await setupGroup(admin);
  const name = uniqueName();
  const firstDevice = await newContext(browser);
  const code = entries.resident.code!;
  expect(await startResident(firstDevice, entries.resident.url, name, code)).toBe(201);
  return { admin, firstDevice, group, entryPath: pathOf(entries.resident.url), code, name };
}

/**
 * 既存のグループに、利用者をもう1人登録した端末を用意する。
 *
 * 体調の記録や要望の一覧で、利用者ごとの区別を確かめるために使う。
 * 端末のコンテキストは呼び出し側で閉じる。
 */
export async function addResident(
  browser: Browser,
  admin: BrowserContext,
  groupId: string,
  name = uniqueName("ゆき"),
): Promise<{ device: BrowserContext; name: string }> {
  const entries = await getEntries(admin, groupId);
  const device = await newContext(browser);
  expect(await startResident(device, entries.resident.url, name, entries.resident.code!)).toBe(201);
  return { device, name };
}
