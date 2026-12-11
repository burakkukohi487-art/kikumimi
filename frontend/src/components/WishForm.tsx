"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { CountedTextarea } from "@/components/CountedTextarea";
import { api, ApiError } from "@/lib/api";
import { residentFormMessages, wishCategoryLabels } from "@/lib/messages";
import type { WishCategory } from "@/lib/types";

// 短い文の上限(FR-026)。backend の WishCreate と同じ値
const NOTE_MAX = 100;

// お礼を読み終えるくらいの間を置いて /home に戻す。急がせないよう短すぎない長さにする
const RETURN_HOME_MS = 4_000;

// 画面に並べる順。よく使うものを上に置き、「そのほか」を最後にする
const CATEGORIES: WishCategory[] = ["talk", "drink", "room_temp", "health", "other"];

/** /home に移る。/home の「おくったおねがい」を、今送ったものを含めて取得し直す。 */
function goHomeWith(router: ReturnType<typeof useRouter>) {
  router.replace("/home");
  router.refresh();
}

/**
 * 利用者が職員に要望を伝える画面(contracts/screens.md の「要望の流れ」)。
 *
 * 項目を選ぶ → 確かめる(短い文は任意)→ 送る、の3段階で、1画面の主な操作を1つにする
 * (research R10)。「もどる」「やめる」は主な操作より目立たない形にする。
 *
 * `submission_id` は画面を開いたときに1回だけ作り、送り直しでも同じ値を使う。通信が
 * 途切れて応答が届かなくても、送り直しが2件目の要望にならないようにするためである
 * (FR-019、research R4)。項目を選び直しても作り直さない。送る前なので、何も保存されて
 * いないからである。
 */
export function WishForm() {
  const router = useRouter();
  const [submissionId] = useState(() => crypto.randomUUID());
  const [category, setCategory] = useState<WishCategory | null>(null);
  const [note, setNote] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [failed, setFailed] = useState(false);
  const [sent, setSent] = useState(false);

  useEffect(() => {
    if (!sent) {
      return;
    }
    const timer = setTimeout(() => goHomeWith(router), RETURN_HOME_MS);
    return () => clearTimeout(timer);
  }, [sent, router]);

  function goHome() {
    goHomeWith(router);
  }

  async function send() {
    if (category === null) {
      return;
    }
    setSubmitting(true);
    setFailed(false);
    try {
      await api("/api/device/wishes", {
        method: "POST",
        body: { submission_id: submissionId, category, note },
      });
      setSent(true);
    } catch (e) {
      if (e instanceof ApiError && e.code === "device_not_found") {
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
        <h1>{residentFormMessages.wish_sent}</h1>
        <button className="resident-primary" type="button" onClick={goHome}>
          もどる
        </button>
      </>
    );
  }

  if (category === null) {
    return (
      <>
        <h1>おねがいを、えらんでください</h1>
        <ul className="resident-choices">
          {CATEGORIES.map((value) => (
            <li key={value}>
              <button className="resident-choice" type="button" onClick={() => setCategory(value)}>
                {wishCategoryLabels[value]}
              </button>
            </li>
          ))}
        </ul>
        <p>
          <button className="resident-secondary" type="button" onClick={goHome}>
            やめる
          </button>
        </p>
      </>
    );
  }

  return (
    <>
      <p>このおねがいを、職員さんにおくります</p>
      <h1 className="resident-chosen">{wishCategoryLabels[category]}</h1>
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
      <button className="resident-primary" type="button" onClick={send} disabled={submitting}>
        これでおくる
      </button>
      <div className="resident-row">
        <button
          className="resident-secondary"
          type="button"
          onClick={() => setCategory(null)}
          disabled={submitting}
        >
          もどる
        </button>
        <button className="resident-secondary" type="button" onClick={goHome} disabled={submitting}>
          やめる
        </button>
      </div>
    </>
  );
}
