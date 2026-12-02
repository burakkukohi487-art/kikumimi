/**
 * 同じブラウザのタブの間で、ログインの変化を知らせる。
 *
 * ログインの Cookie はタブの間で共有されるので、別のタブでログアウトやアカウントの
 * 切り替えをすると、開いたままのタブは知らないうちに前のアカウントの画面を見せ続け、
 * 次の操作は新しいアカウントで行われてしまう。知らせを受けたタブは、
 * `/api/auth/me` で今のログインを確かめ直す(`AccountWatcher`)。
 */

const CHANNEL_NAME = "kikumimi-admin";

/**
 * 別のタブへ送る知らせ。中身は「確かめ直して」の合図と送ったタブの印だけで、
 * アカウントの情報は載せない。
 */
type AccountMessage = { type: "changed"; from: string };

// このタブの印。自分のタブで起こした変化には反応しない。ログアウトしたタブがログイン画面へ
// 移る途中で、理由付きのログイン画面へもう一度移されるのを防ぐため。
// 「一度送ったら以後は無視する」形のフラグにすると、同じタブで2回目以降に起きた
// ほかのタブの変化まで無視してしまうので、送り手で見分ける。
// crypto.randomUUID は HTTPS か localhost でしか使えず、展示の LAN の HTTP では動かないので使わない
const TAB_ID = `${Date.now().toString(36)}-${Math.random().toString(36).slice(2)}`;

/** ログイン、登録、ログアウトの直後に呼び、ほかのタブへ知らせる。 */
export function notifyAccountChanged(): void {
  try {
    const channel = new BroadcastChannel(CHANNEL_NAME);
    channel.postMessage({ type: "changed", from: TAB_ID } satisfies AccountMessage);
    channel.close();
  } catch {
    // BroadcastChannel がないブラウザでも、タブに戻ったときの確認で気づける
  }
}

/**
 * ほかのタブからの知らせを待つ。
 *
 * @param onChanged 知らせを受けたときに呼ぶ関数。
 * @returns 待つのをやめる関数。
 */
export function listenAccountChanged(onChanged: () => void): () => void {
  let channel: BroadcastChannel;
  try {
    channel = new BroadcastChannel(CHANNEL_NAME);
  } catch {
    return () => {};
  }
  channel.onmessage = (event: MessageEvent<AccountMessage>) => {
    if (event.data?.type === "changed" && event.data.from !== TAB_ID) {
      onChanged();
    }
  };
  return () => channel.close();
}
