/**
 * エラーコードと表示する文言の対応。
 *
 * API はエラーコードだけを返し、文言は frontend が持つ。利用者向けの文言は、利用者を否定せず、
 * 次にすべきことを平易に案内する(FR-023)。
 */

/** 利用者向けの文言(contracts/screens.md の「主な文言の方針」)。 */
export const residentMessages = {
  invalid_code: "コードをもう一度確かめてみましょう",
  code_unavailable: "職員さんに伝えましょう",
  pending: "職員さんが確認しています。少しお待ちください",
  rejected: "同じお名前の方がいらっしゃるようです。フルネームやあだ名で教えてください",
  validation_error: "お名前を入れてみましょう(20文字まで)",
  no_entry: "はじめるには、職員さんに入口を教えてもらいましょう",
  unknown_error: "うまくいきませんでした。もう一度押してみましょう",
} as const;

/** 管理者向けの文言。 */
export const adminMessages: Record<string, string> = {
  invalid_credentials: "メールアドレスまたはパスワードが違います",
  email_taken: "このメールアドレスは使えません",
  validation_error: "入力の形式を確かめてください",
  not_authenticated: "ログインしてください",
  owner_required: "この操作はオーナーのみ行えます",
  not_found: "見つかりませんでした",
  invalid_code: "コードが違います",
  code_unavailable: "このコードは使えません。オーナーに新しいコードを発行してもらってください",
  already_decided: "この申請はすでに処理されています",
  last_owner: "グループには1名以上のオーナーが必要なため、最後のオーナーの権限は取り消せません",
  unknown_error: "うまくいきませんでした。もう一度お試しください",
  // ログイン画面へ移した理由と、別のタブでの切り替え(lib/auth-path.ts の LoginReason)
  session_expired: "ログインの有効期限が切れたか、別の画面でログアウトされました。もう一度ログインしてください",
  logged_out: "別のタブでログアウトされました。もう一度ログインしてください",
  account_switched: "別のタブでアカウントが切り替わったため、表示を切り替えました",
};

/** 利用者向けのエラーの文言を返す。知らないコードは汎用の文言にする。 */
export function residentMessage(code: string): string {
  return code in residentMessages
    ? residentMessages[code as keyof typeof residentMessages]
    : residentMessages.unknown_error;
}

/** 管理者向けのエラーの文言を返す。知らないコードは汎用の文言にする。 */
export function adminMessage(code: string): string {
  return adminMessages[code] ?? adminMessages.unknown_error;
}
