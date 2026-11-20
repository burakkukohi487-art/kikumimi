/**
 * 利用者の端末の状態による振り分け。
 *
 * どの画面を見せるかは、端末の状態だけで決める(contracts/screens.md)。
 * 利用者はログインしないので、URL ではなく端末の記憶をたよりに案内する。
 */

import { serverGet } from "./server-api";
import type { DeviceState } from "./types";

/**
 * Server Component から、今の端末の状態を取得する。
 *
 * 端末の Cookie がなくてもエラーにはならず、`none` が返る。
 */
export async function getDeviceState(): Promise<DeviceState> {
  return serverGet<DeviceState>("/api/device");
}

/**
 * 利用者として利用中の端末か判定する。利用中の間は、管理者として登録もログインもできない
 * (FR-044、R19)。backend の `no_device_in_use` と同じ条件にする。
 */
export function isDeviceInUse(device: DeviceState): boolean {
  return device.state === "registered" || device.state === "pending";
}

/**
 * 端末の状態から、表示すべき画面のパスを返す。
 *
 * @param device 端末の状態。
 * @returns 移動先のパス。
 */
export function deviceDestination(device: DeviceState): string {
  switch (device.state) {
    case "none":
      return "/";
    case "registered":
      return "/home";
    case "pending":
      return "/pending";
    case "rejected":
    case "unregistered":
      // 解除や却下の後は、同じグループの入口の入力画面へ戻す
      return `/e/${encodeURIComponent(device.entry_token)}`;
  }
}
