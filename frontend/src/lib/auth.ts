/**
 * 管理者のログインに関わる振り分け。
 */

import { cookies } from "next/headers";
import { notFound, redirect } from "next/navigation";

import { loginPath } from "./auth-path";
import { isStatus, serverGet } from "./server-api";
import type { Me } from "./types";

export { loginPath } from "./auth-path";

// backend/app/deps.py の ADMIN_COOKIE と同じ名前
const ADMIN_COOKIE = "kikumimi_admin";

const DEFAULT_NEXT = "/admin";

/**
 * ログイン後の移動先を、サイト内の相対パスに限る。
 *
 * `next` をそのまま使うと、`//evil.example` などで外部のサイトへ誘導されてしまう
 * (オープンリダイレクト)。ブラウザは URL の中のタブや改行を取り除き、`\` を `/` と
 * 同じに扱うので、それらを含むものも受け付けない。
 *
 * @param next クエリの `next` の値。
 * @returns 安全な移動先。受け付けられなければ `/admin`。
 */
export function safeNext(next: string | null | undefined): string {
  if (
    !next ||
    !next.startsWith("/") ||
    next.startsWith("//") ||
    /[\\\u0000-\u001f\u007f]/.test(next)
  ) {
    return DEFAULT_NEXT;
  }
  try {
    const base = "http://kikumimi.invalid";
    const url = new URL(next, base);
    // `/.//evil.example` のように、`.` や `..` を正規化した後で `//` から始まるものがある。
    // 返すのは正規化した後のパスなので、確かめるのもその後の値にする
    if (url.origin !== base || url.pathname.startsWith("//")) {
      return DEFAULT_NEXT;
    }
    return url.pathname + url.search + url.hash;
  } catch {
    return DEFAULT_NEXT;
  }
}

/**
 * 未ログインの画面をログイン画面へ移す。
 *
 * ログインの Cookie が残っているのに 401 なら、ログインが切れたか別の画面でログアウト
 * された。そのときだけ理由を出す。初めて開いた人に「切れました」と出さないためである。
 */
async function redirectToLogin(path: string): Promise<never> {
  const hadSession = (await cookies()).has(ADMIN_COOKIE);
  redirect(loginPath(path, hadSession ? "session_expired" : undefined));
}

/**
 * ログイン中の管理者を返す。未ログインならログイン画面へ移動する。
 *
 * Server Component の最初に呼ぶ。権限の判定そのものは API が行い(FR-033)、
 * ここでは画面の振り分けだけを行う。
 *
 * @param path 今の画面のパス。ログイン後にここへ戻す。
 */
export async function requireAdmin(path: string): Promise<Me> {
  try {
    return await serverGet<Me>("/api/auth/me");
  } catch (error) {
    if (isStatus(error, 401)) {
      await redirectToLogin(path);
    }
    throw error;
  }
}

/**
 * 管理者としてログイン中か確かめる。移動はしない。
 *
 * 利用者の画面で、ログイン中なら利用者として始めさせないために使う(FR-044、R19)。
 */
export async function isAdminLoggedIn(): Promise<boolean> {
  try {
    await serverGet<Me>("/api/auth/me");
    return true;
  } catch (error) {
    if (isStatus(error, 401)) {
      return false;
    }
    throw error;
  }
}

/**
 * 管理画面のデータを取得する。所属していないグループなら 404 の画面にする。
 *
 * 401 はログイン画面へ移動する。`requireAdmin` の後でもログインは切れうるためである。
 *
 * @param apiPath API のパス。
 * @param pagePath 今の画面のパス。
 */
export async function adminGet<T>(apiPath: string, pagePath: string): Promise<T> {
  try {
    return await serverGet<T>(apiPath);
  } catch (error) {
    if (isStatus(error, 404)) {
      notFound();
    }
    if (isStatus(error, 401)) {
      await redirectToLogin(pagePath);
    }
    throw error;
  }
}
