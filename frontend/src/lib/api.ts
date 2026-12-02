/**
 * ブラウザから API を呼ぶ。
 *
 * ブラウザは Next.js とだけ通信し、`/api/*` は next.config.ts の rewrites で FastAPI へ
 * 転送される(R1)。同一オリジンなので Cookie はそのまま送られる。
 */

import { loginPath } from "./auth-path";

/** API が返したエラー。`code` は contracts/api.md のエラーコード。 */
export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
  ) {
    super(`${status} ${code}`);
    this.name = "ApiError";
  }
}

/** 応答をエラーの形 `{status, code}` に変換する。本文が想定外でも落ちないようにする。 */
export async function toApiError(response: Response): Promise<ApiError> {
  let code = "unknown_error";
  try {
    const body = (await response.json()) as { error?: { code?: unknown } };
    if (typeof body.error?.code === "string") {
      code = body.error.code;
    }
  } catch {
    // 本文が JSON でない(転送先が落ちているなど)場合は unknown_error のままにする
  }
  return new ApiError(response.status, code);
}

/**
 * グループの画面での操作が、画面を開いた後の変化で失敗したかを返す。
 *
 * - 404 `not_found`: 自分がグループから外されたか、操作の対象(利用者や申請など)が
 *   他の管理者に処理された。
 * - 403 `owner_required`: 別のタブや他のオーナーの操作で、自分のオーナー権限が取り消された。
 *
 * ボタンの横にエラーを出すだけでは、古い表示のまま同じ操作をくり返させてしまうので、
 * 呼び出し側はこのとき画面を取得し直す。所属がなければサーバーの描画が 404 の画面になり、
 * 対象だけがなければ一覧から消え、権限がなければオーナー用のボタンが消える。
 */
export function isStaleView(error: unknown): boolean {
  return (
    error instanceof ApiError && (error.code === "not_found" || error.code === "owner_required")
  );
}

type Options = {
  method?: "GET" | "POST" | "PUT" | "DELETE";
  body?: unknown;
  /**
   * 401 `not_authenticated` のときにログイン画面へ移動するか。既定は true。
   * 操作中にログインが切れたとき、ログイン後に元の画面へ戻すため。
   */
  redirectOnUnauthenticated?: boolean;
};

/**
 * API を呼び、成功なら本文を返す。
 *
 * @throws {ApiError} 2xx 以外の応答。
 */
export async function api<T = unknown>(path: string, options: Options = {}): Promise<T> {
  const { method = options.body === undefined ? "GET" : "POST", body } = options;
  const response = await fetch(path, {
    method,
    headers: body === undefined ? undefined : { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
    cache: "no-store",
  });
  if (!response.ok) {
    const error = await toApiError(response);
    if (
      error.status === 401 &&
      error.code === "not_authenticated" &&
      options.redirectOnUnauthenticated !== false
    ) {
      const next = window.location.pathname + window.location.search;
      // この関数はコンポーネントの外から呼ばれるので useRouter を使えない。
      // 画面の状態もログインの切れた古いものなので、読み込み直してよい。
      // 何もしていないのに画面が変わったと思わせないよう、理由も伝える
      window.location.assign(loginPath(next, "session_expired"));
    }
    throw error;
  }
  if (response.status === 204) {
    return undefined as T;
  }
  return (await response.json()) as T;
}
