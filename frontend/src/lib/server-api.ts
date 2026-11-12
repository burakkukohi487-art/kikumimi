/**
 * Server Component から API を呼ぶ。
 *
 * SSR はブラウザを経由しないので、コンテナ内の `BACKEND_URL` へ直接問い合わせ、
 * ブラウザから届いた Cookie をそのまま付ける。
 */

import { cookies } from "next/headers";

import { ApiError, toApiError } from "./api";

const backendUrl = process.env.BACKEND_URL ?? "http://localhost:8000";

/**
 * API を GET し、成功なら本文を返す。
 *
 * 端末やログインの状態で画面を振り分けるので、結果をキャッシュしない。
 *
 * @throws {ApiError} 2xx 以外の応答。
 */
export async function serverGet<T>(path: string): Promise<T> {
  const cookieStore = await cookies();
  const response = await fetch(`${backendUrl}${path}`, {
    headers: { cookie: cookieStore.toString() },
    cache: "no-store",
  });
  if (!response.ok) {
    throw await toApiError(response);
  }
  return (await response.json()) as T;
}

/** エラーが指定のステータスか判定する。 */
export function isStatus(error: unknown, status: number): error is ApiError {
  return error instanceof ApiError && error.status === status;
}
