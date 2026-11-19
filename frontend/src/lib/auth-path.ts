/**
 * ログイン画面の URL。サーバーとブラウザの両方から使うので、サーバー専用の処理を含めない。
 */

/**
 * ログイン画面へ移した理由。ログイン画面は、この値のときだけ案内を表示する。
 *
 * - `session_expired`: ログインが切れた状態で、画面を開いたり操作したりした
 * - `logged_out`: 別のタブでログアウトされたことに気づいた
 */
export const LOGIN_REASONS = ["session_expired", "logged_out"] as const;

export type LoginReason = (typeof LOGIN_REASONS)[number];

/** クエリの値が、決まった理由のどれかであるか確かめる。任意の文字列を画面に出さないため。 */
export function isLoginReason(value: unknown): value is LoginReason {
  return typeof value === "string" && (LOGIN_REASONS as readonly string[]).includes(value);
}

/**
 * ログイン画面の URL を作る。ログイン後に `path` へ戻す。
 *
 * @param path 今の画面のパス。
 * @param reason ログイン画面へ移す理由。初めて開いたときなど、理由を出さない場合は省く。
 */
export function loginPath(path: string, reason?: LoginReason): string {
  const query = new URLSearchParams({ next: path });
  if (reason) {
    query.set("reason", reason);
  }
  return `/admin/login?${query.toString()}`;
}
