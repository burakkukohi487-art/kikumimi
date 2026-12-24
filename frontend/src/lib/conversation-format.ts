/**
 * 管理画面で会話を表示するための書式。
 */

import type { ConversationEndReason } from "./types";

/**
 * 会話の開始日時の書式。
 *
 * 施設は日本にあるので、サーバーのタイムゾーンにかかわらず日本の時刻で表示する。
 */
export const dateTimeFormat = new Intl.DateTimeFormat("ja-JP", {
  timeZone: "Asia/Tokyo",
  year: "numeric",
  month: "numeric",
  day: "numeric",
  hour: "2-digit",
  minute: "2-digit",
});

/** 会話の中の発言の時刻の書式。日付は見出しの開始日時で分かるので、時刻だけにする。 */
export const timeFormat = new Intl.DateTimeFormat("ja-JP", {
  timeZone: "Asia/Tokyo",
  hour: "2-digit",
  minute: "2-digit",
});

const END_REASON_LABEL = {
  resident: "おわる",
  idle: "しばらく操作なし",
} as const;

/**
 * 会話の終わり方の表示名を返す。
 *
 * @param reason 終わり方。null なら会話中。
 */
export function endReasonLabel(reason: ConversationEndReason): string {
  return reason === null ? "会話中" : END_REASON_LABEL[reason];
}
