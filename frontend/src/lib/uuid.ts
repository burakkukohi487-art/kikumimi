/**
 * 送信の ID(`submission_id`)に使う UUIDv4 を作る(005 research R4)。
 *
 * `crypto.randomUUID` は安全なコンテキスト(HTTPS か localhost)でしか使えない。施設の
 * タブレットからは LAN の IP アドレスの HTTP で開くことがあるので、どこでも使える
 * `crypto.getRandomValues` から作る。
 *
 * @returns UUIDv4 の文字列。
 */
export function newUuid(): string {
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  // RFC 9562 の版(4)と変種(10xx)のビットを立てる
  bytes[6] = (bytes[6] & 0x0f) | 0x40;
  bytes[8] = (bytes[8] & 0x3f) | 0x80;
  const hex = Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("");
  return `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20)}`;
}
