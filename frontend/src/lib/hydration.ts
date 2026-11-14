import { useSyncExternalStore } from "react";

const subscribe = () => () => {};

/**
 * 画面がハイドレーション済み(React がイベントを受け付ける状態)かを返す。
 *
 * ハイドレーション前に入力した値は、ハイドレーションのときに React の状態(空)で
 * 上書きされて消える。送信ボタンを押しても `onSubmit` がまだ付いていないので、何も送られない。
 * 遅いタブレットや起動直後のサーバーでは、JS の読み込みが間に合わないことがある。
 * サーバーでの描画とハイドレーション中は false、その後は true になるので、
 * フォームの入力欄と送信ボタンの `disabled` に使い、準備ができるまで操作させない。
 */
export function useHydrated(): boolean {
  return useSyncExternalStore(
    subscribe,
    () => true,
    () => false,
  );
}
