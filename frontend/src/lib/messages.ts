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
  // 職員がログインしたまま端末を渡したときの案内。利用者ではなく職員に読んでもらう文言
  admin_logged_in:
    "管理者としてログインしています。利用者として始めるには、管理画面でログアウトしてから、もう一度この入口を開いてください",
  unknown_error: "うまくいきませんでした。もう一度押してみましょう",
} as const;

/** 管理者向けの文言。 */
export const adminMessages: Record<string, string> = {
  invalid_credentials: "メールアドレスまたはパスワードが違います",
  email_taken: "このメールアドレスは使えません",
  validation_error: "入力の形式を確かめてください",
  // 送る前に画面で確かめる長さ。上限は backend の検証と同じ
  name_too_long: "名前は20文字までにしてください",
  group_name_too_long: "グループ名は50文字までにしてください",
  password_too_short: "パスワードは8文字以上にしてください",
  password_too_long: "パスワードは128文字までにしてください",
  not_authenticated: "ログインしてください",
  owner_required: "この操作はオーナーのみ行えます",
  not_found: "見つかりませんでした",
  invalid_code: "コードが違います",
  code_required: "招待コードを入力してください",
  code_unavailable: "このコードは使えません。オーナーに新しいコードを発行してもらってください",
  already_decided: "この申請はすでに処理されています",
  device_expired:
    "申請した端末の有効期間が過ぎているため、承認できません。却下して、もう一度入力してもらってください",
  last_owner: "グループには1名以上のオーナーが必要です",
  unknown_error: "うまくいきませんでした。もう一度お試しください",
  // ログイン画面へ移した理由と、別のタブでの切り替え(lib/auth-path.ts の LoginReason)
  session_expired: "ログインの有効期限が切れたか、別の画面でログアウトされました。もう一度ログインしてください",
  logged_out: "別のタブでログアウトされました。もう一度ログインしてください",
  account_switched: "別のタブでアカウントが切り替わったため、表示を切り替えました",
  // 1つのブラウザで管理者と利用者を同時に使わせない(FR-044、R19)
  device_in_use:
    "このブラウザは利用者の画面として使われています。管理者としてログインするには、利用者の画面で「利用者を切り替える」(確認待ちのときは「ちがう名前で入れなおす」)を押してから、もう一度開いてください",
};

// ---------- 005: 体調の記録と要望(specs/005-health-requests/contracts/screens.md) ----------

/** 要望の項目の言葉(FR-008)。API は項目をコードで返し、言葉は frontend が持つ。 */
export const wishCategoryLabels = {
  talk: "話を聞いてほしい",
  drink: "飲み物がほしい",
  room_temp: "部屋が暑い・寒い",
  health: "体のことで相談したい",
  other: "そのほか",
} as const;

/** 要望の状態の、利用者向けの言葉(FR-027)。急かしたり不安にさせたりしない言い方にする。 */
export const wishStatusLabels = {
  open: "職員さんに届いています",
  done: "職員さんが対応しました",
} as const;

/** 体調の記録と要望の、利用者向けの文言。 */
export const residentFormMessages = {
  health_sent: "ありがとうございました。きょうの体調をおくりました",
  // マイナスの答えがあったときだけ足す(FR-006)。急ぐときは記録ではなく職員を呼んでもらう
  health_notified: "職員さんにお知らせしました。急ぐときは、職員さんを呼んでください",
  checked_today: "きょうの体調は、おくってあります",
  wish_sent: "職員さんに伝えました",
  send_failed: "うまくおくれませんでした。もう一度おしてみてください",
  call_staff: "急ぐときは職員さんを呼んでください",
} as const;

/** 管理画面での、体調の記録と要望の操作の文言。 */
export const healthAdminMessages: Record<string, string> = {
  // 2人の管理者が同じものを操作したとき(research R5)。古い表示のまま操作させないため取り直す
  already_done: "ほかの管理者がすでに操作しました",
  already_open: "ほかの管理者がすでに操作しました",
  already_confirmed: "ほかの管理者がすでに操作しました",
  already_unconfirmed: "ほかの管理者がすでに操作しました",
  questions_changed:
    "ほかの管理者が質問を変更しました。開き直してから、もう一度変更してください",
};

/** 利用者向けのエラーの文言を返す。知らないコードは汎用の文言にする。 */
export function residentMessage(code: string): string {
  return code in residentMessages
    ? residentMessages[code as keyof typeof residentMessages]
    : residentMessages.unknown_error;
}

/** 管理者向けのエラーの文言を返す。知らないコードは汎用の文言にする。 */
export function adminMessage(code: string): string {
  return adminMessages[code] ?? healthAdminMessages[code] ?? adminMessages.unknown_error;
}
