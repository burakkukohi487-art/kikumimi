"use client";

import { useEffect } from "react";

import { api } from "@/lib/api";

/**
 * 利用者画面を開くたびに、端末の Cookie の期限を延ばす。画面には何も出さない。
 *
 * Server Component からは Cookie を更新できないので、ブラウザから API を呼ぶ(R5)。
 * ブラウザは Cookie の期限を最長400日に制限するので、延ばさないと、長く使っている
 * 利用者が突然、未登録の端末に戻ってしまう。
 */
export function DeviceTouch() {
  useEffect(() => {
    // 失敗しても利用は続けられる。次に開いたときにもう一度試す
    api("/api/device/touch", { method: "POST" }).catch(() => {});
  }, []);
  return null;
}
