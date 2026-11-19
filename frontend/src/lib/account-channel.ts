/**
 * 同じブラウザのタブの間で、ログインの変化を知らせる。
 *
 * ログインの Cookie はタブの間で共有されるので、別のタブでログアウトやアカウントの
 * 切り替えをすると、開いたままのタブは知らないうちに前のアカウントの画面を見せ続け、
 * 次の操作は新しいアカウントで行われてしまう。知らせを受けたタブは、
 * `/api/auth/me` で今のログインを確かめ直す(`AccountWatcher`)。
 */

const CHANNEL_NAME = "kikumimi-admin";

/** 別のタブへ送る知らせ。中身は「確かめ直して」の合図だけで、アカウントの情報は載せない。 */
type AccountMessage = { type: "changed" };

// 自分のタブで起こした変化には反応しない。ログアウトしたタブがログイン画面へ移る途中で、
// 理由付きのログイン画面へもう一度移されるのを防ぐため
let changedHere = false;

/** ログイン、登録、ログアウトの直後に呼び、ほかのタブへ知らせる。 */
export function notifyAccountChanged(): void {
  changedHere = true;
  try {
    const channel = new BroadcastChannel(CHANNEL_NAME);
    channel.postMessage({ type: "changed" } satisfies AccountMessage);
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
    if (event.data?.type === "changed" && !changedHere) {
      onChanged();
    }
  };
  return () => channel.close();
}
