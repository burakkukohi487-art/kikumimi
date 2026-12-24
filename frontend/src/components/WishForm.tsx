"use client";

import { useRouter } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";

import { CountedTextarea } from "@/components/CountedTextarea";
import { api, ApiError } from "@/lib/api";
import { useHydrated } from "@/lib/hydration";
import { residentFormMessages, wishCategoryLabels } from "@/lib/messages";
import type { WishCategory } from "@/lib/types";
import { newUuid } from "@/lib/uuid";

// 短い文の上限(FR-026)。backend の WishCreate と同じ値
const NOTE_MAX = 100;

/** お礼を出してから `/home` に戻るまでの時間。体調の記録(HealthCheckForm)と同じにする。 */
const RETURN_HOME_MS = 6_000;

/**
 * 画面を切り替えた直後に、項目と「もどる」の押下を受け付けない時間。
 *
 * 体調の記録(HealthCheckForm の STEP_GUARD_MS)と同じ理由である。素早く2回押すと、2回目が
 * 次の画面の同じ位置のボタンを押したことになる。たとえば確かめる画面の「もどる」を2回押すと、
 * 項目の画面の同じ位置にある項目を、選ぶつもりもなく選んでしまう。
 */
const STEP_GUARD_MS = 400;

// 画面に並べる順。よく使うものを上に置き、「そのほか」を最後にする
const CATEGORIES: WishCategory[] = ["talk", "drink", "room_temp", "health", "other"];

/**
 * 利用者が職員に要望を伝える画面(contracts/screens.md の「要望の流れ」)。
 *
 * 項目を選ぶ → 確かめる(短い文は任意)→ 送る、の3段階で、1画面の主な操作を1つにする
 * (research R10)。「もどる」「やめる」は主な操作より目立たない形にする。
 *
 * `submission_id` は画面を開いたときに項目ごとに1つずつ作り、同じ項目の送り直しでは同じ値を
 * 使う。通信が途切れて応答が届かなくても、送り直しが2件目の要望にならないようにするためである
 * (FR-019、research R4)。項目の間で共有しないのは、応答が途切れた後で別の項目に選び直して
 * 送ると、backend が最初の要望の再送とみなし、選び直した要望が届かないためである。
 */
export function WishForm() {
  const router = useRouter();
  const [submissionIds] = useState(
    () => Object.fromEntries(CATEGORIES.map((c) => [c, newUuid()])) as Record<WishCategory, string>,
  );
  const [category, setCategory] = useState<WishCategory | null>(null);
  const [note, setNote] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [failed, setFailed] = useState(false);
  const [sent, setSent] = useState(false);
  const headingRef = useRef<HTMLHeadingElement>(null);
  // 準備(ハイドレーション)の前に押した項目は、何も起きずに失われる。押しても進まないと
  // 利用者が戸惑うので、準備ができるまでボタンを押せないようにする(001 の useHydrated)
  const hydrated = useHydrated();
  // 画面を切り替えた直後の短い間、項目と「もどる」を押せなくする(STEP_GUARD_MS)
  const [stepLocked, setStepLocked] = useState(false);
  const unlockTimer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);

  useEffect(() => () => clearTimeout(unlockTimer.current), []);

  // 画面が切り替わったら見出しに移り、読み上げでも今の画面が分かるようにする
  useEffect(() => {
    headingRef.current?.focus();
  }, [category, sent]);

  const goHome = useCallback(() => {
    router.replace("/home");
    // /home の「おくったおねがい」を、今送ったものを含めて取得し直す
    router.refresh();
  }, [router]);

  useEffect(() => {
    if (!sent) {
      return;
    }
    const timer = setTimeout(goHome, RETURN_HOME_MS);
    return () => clearTimeout(timer);
  }, [sent, goHome]);

  /** 項目を選び直す画面と確かめる画面を切り替え、直後の短い間は押せなくする。 */
  function moveTo(next: WishCategory | null) {
    setCategory(next);
    // 前の項目の失敗の案内を、選び直した項目の画面に残さない
    setFailed(false);
    setStepLocked(true);
    clearTimeout(unlockTimer.current);
    unlockTimer.current = setTimeout(() => setStepLocked(false), STEP_GUARD_MS);
  }

  async function onSubmit(event: React.FormEvent) {
    event.preventDefault();
    if (category === null || submitting) {
      return;
    }
    setSubmitting(true);
    setFailed(false);
    try {
      await api("/api/device/wishes", {
        method: "POST",
        body: { submission_id: submissionIds[category], category, note },
      });
      setSent(true);
    } catch (error) {
      if (error instanceof ApiError && error.code === "device_not_found") {
        // 端末の有効期間が過ぎたか、登録が解除された。/home が端末の状態で振り分ける
        goHome();
        return;
      }
      // 選んだ項目と書いた文は残し、同じボタンで送り直せるようにする(FR-018)
      setFailed(true);
      setSubmitting(false);
    }
  }

  if (sent) {
    return (
      <>
        <h1 ref={headingRef} tabIndex={-1}>
          {residentFormMessages.wish_sent}
        </h1>
        <button className="resident-primary" type="button" onClick={goHome}>
          もどる
        </button>
      </>
    );
  }

  const quit = (
    <button
      className="resident-secondary"
      type="button"
      onClick={() => router.push("/home")}
      // 送信中にやめると、やめたつもりでも要望が届くので押せないようにする。
      // 画面を切り替えた直後も止める。項目の画面には「もどる」がないので、「やめる」が
      // 確かめる画面の「もどる」と同じ位置に来て、2回押しの2回目が当たるためである
      disabled={!hydrated || submitting || stepLocked}
    >
      やめる
    </button>
  );

  if (category === null) {
    return (
      <>
        <h1 ref={headingRef} tabIndex={-1}>
          おねがいを、えらんでください
        </h1>
        <ul className="resident-choices">
          {CATEGORIES.map((value) => (
            <li key={value}>
              <button
                className="resident-choice"
                type="button"
                onClick={() => moveTo(value)}
                disabled={!hydrated || stepLocked}
              >
                {wishCategoryLabels[value]}
              </button>
            </li>
          ))}
        </ul>
        <div className="resident-subactions">{quit}</div>
      </>
    );
  }

  return (
    <form className="resident-form" onSubmit={onSubmit}>
      <p>このおねがいを、職員さんにおくります</p>
      <h1 ref={headingRef} tabIndex={-1} className="resident-chosen">
        {wishCategoryLabels[category]}
      </h1>
      <CountedTextarea
        label="ひとこと"
        hint="書かなくても、おくれます。"
        value={note}
        onChange={setNote}
        max={NOTE_MAX}
      />
      {failed && (
        <p className="resident-error" role="alert">
          {residentFormMessages.send_failed}
        </p>
      )}
      {/* 項目の2回押しの2回目が、画面の大きさによってはこのボタンに当たるので、切り替えの直後は止める */}
      <button
        className="resident-primary"
        type="submit"
        disabled={submitting || !hydrated || stepLocked}
      >
        これでおくる
      </button>
      <div className="resident-subactions">
        <button
          className="resident-secondary"
          type="button"
          onClick={() => moveTo(null)}
          disabled={submitting || stepLocked}
        >
          もどる
        </button>
        {quit}
      </div>
    </form>
  );
}
