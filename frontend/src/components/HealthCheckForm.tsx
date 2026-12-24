"use client";

import { useRouter } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";

import { CountedTextarea } from "@/components/CountedTextarea";
import { api, ApiError } from "@/lib/api";
import { useHydrated } from "@/lib/hydration";
import { residentFormMessages } from "@/lib/messages";
import type { DeviceHealthQuestions, HealthCheckCreated } from "@/lib/types";
import { newUuid } from "@/lib/uuid";

/** 自由記入の上限(FR-033)。backend の検証と同じ値。 */
const NOTE_MAX = 200;

/** お礼を出してから `/home` に戻るまでの時間。読み終える前に消えないよう、数秒おく。 */
const RETURN_HOME_MS = 6_000;

/**
 * 画面を切り替えた直後に、答えと「もどる」の押下を受け付けない時間。
 *
 * 反応がないと思って素早く2回押すと、2回目が次の画面の同じ位置のボタン(次の質問の答えや
 * 「もどる」)を押したことになり、選んでいない答えで進んでしまう。スマホは2回のタップを
 * そのまま2回のクリックにするので、ダブルタップの間隔より少し長く止める。「次へ」ボタンを
 * 足す方法は、操作が1回増えて SC-001(既定の3問で5回以内)を満たせないので使わない。
 */
const STEP_GUARD_MS = 400;

type Props = {
  /** 画面を開いたときに取得した質問。送るまでこの質問を使う(spec の Edge Cases)。 */
  questions: DeviceHealthQuestions;
};

/**
 * 体調の記録の流れ(contracts/screens.md の「体調の記録の流れ」)。
 *
 * 質問を1画面に1つずつ出し、答えを選ぶと次へ進む。全問の後に自由記入と「これでおくる」。
 * 答えを選ぶだけで進めるのは、送るまでの操作を少なくするためである(SC-001)。
 * 送信に失敗しても答えと文は残し、同じ `submission_id` で送り直す。サーバーには届いていて
 * 応答だけが失われた場合でも、2件目を保存しないためである(FR-018、FR-019)。
 */
export function HealthCheckForm({ questions }: Props) {
  const router = useRouter();
  const total = questions.questions.length;
  // 画面を開いたときに1回だけ作り、送り直しでも同じ値を使う(research R4)
  const [submissionId] = useState(newUuid);
  // 0〜total-1 は質問、total は自由記入の画面
  const [step, setStep] = useState(0);
  const [answers, setAnswers] = useState<(number | null)[]>(() => Array(total).fill(null));
  const [note, setNote] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [failed, setFailed] = useState(false);
  const [result, setResult] = useState<HealthCheckCreated | null>(null);
  const headingRef = useRef<HTMLHeadingElement>(null);
  // 準備(ハイドレーション)の前に押した答えは、何も起きずに失われる。押しても進まないと
  // 利用者が戸惑うので、準備ができるまでボタンを押せないようにする(001 の useHydrated)
  const hydrated = useHydrated();
  // 画面を切り替えた直後の短い間、答えと「もどる」を押せなくする(STEP_GUARD_MS)。
  // 押下を黙って捨てるのではなく disabled にするので、2回目のタップは次の画面に届かない
  const [stepLocked, setStepLocked] = useState(false);
  const unlockTimer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);

  useEffect(() => () => clearTimeout(unlockTimer.current), []);

  // 画面が切り替わったら見出しに移り、読み上げでも新しい質問が分かるようにする
  useEffect(() => {
    headingRef.current?.focus();
  }, [step, result]);

  const goHome = useCallback(() => {
    router.replace("/home");
    // 「きょうの体調は、おくってあります」を出すため、/home を取得し直す
    router.refresh();
  }, [router]);

  useEffect(() => {
    if (result === null) {
      return;
    }
    const timer = setTimeout(goHome, RETURN_HOME_MS);
    return () => clearTimeout(timer);
  }, [result, goHome]);

  /** 画面を `next` に切り替え、直後の短い間は答えと「もどる」を押せなくする。 */
  function moveTo(next: number) {
    setStep(next);
    setStepLocked(true);
    clearTimeout(unlockTimer.current);
    unlockTimer.current = setTimeout(() => setStepLocked(false), STEP_GUARD_MS);
  }

  function choose(index: number) {
    setAnswers((current) => current.map((value, i) => (i === step ? index : value)));
    moveTo(step + 1);
  }

  async function onSubmit(event: React.FormEvent) {
    event.preventDefault();
    if (submitting) {
      return;
    }
    setSubmitting(true);
    setFailed(false);
    try {
      const created = await api<HealthCheckCreated>("/api/device/health-checks", {
        method: "POST",
        body: {
          submission_id: submissionId,
          question_set_id: questions.question_set_id,
          answers,
          note,
        },
      });
      setResult(created);
    } catch (error) {
      if (error instanceof ApiError && error.code === "device_not_found") {
        // 端末の有効期間が過ぎたか、登録が解除された。/home が端末の状態で振り分ける
        goHome();
        return;
      }
      setFailed(true);
      setSubmitting(false);
    }
  }

  if (result !== null) {
    return (
      <>
        <h1 ref={headingRef} tabIndex={-1}>
          {residentFormMessages.health_sent}
        </h1>
        {result.has_negative && (
          <p className="resident-notice" role="status">
            {residentFormMessages.health_notified}
          </p>
        )}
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
      // 送信中にやめると、やめたつもりでも記録が保存されるので押せないようにする。
      // 画面を切り替えた直後も止める。1問目には「もどる」がないので、「やめる」が2問目の
      // 「もどる」と同じ位置に来て、2回押しの2回目が当たるためである
      disabled={!hydrated || submitting || stepLocked}
    >
      やめる
    </button>
  );
  const back = step > 0 && (
    <button
      className="resident-secondary"
      type="button"
      onClick={() => moveTo(step - 1)}
      disabled={submitting || stepLocked}
    >
      もどる
    </button>
  );

  if (step < total) {
    const current = questions.questions[step];
    return (
      <>
        <p className="resident-progress">
          しつもん {step + 1} / {total}
        </p>
        <h1 ref={headingRef} tabIndex={-1}>
          {current.text}
        </h1>
        <div className="resident-choices" role="group" aria-label={current.text}>
          {current.choices.map((label, index) => (
            <button
              key={index}
              className="resident-choice"
              type="button"
              aria-pressed={answers[step] === index}
              onClick={() => choose(index)}
              disabled={!hydrated || stepLocked}
            >
              {/* 選んだことは aria-pressed で伝わるので、印は読み上げない */}
              {answers[step] === index && <span aria-hidden="true">✓ </span>}
              {label}
            </button>
          ))}
        </div>
        <div className="resident-subactions">
          {back}
          {quit}
        </div>
      </>
    );
  }

  return (
    <form className="resident-form" onSubmit={onSubmit}>
      <h1 ref={headingRef} tabIndex={-1}>
        ほかに伝えたいことはありますか
      </h1>
      <CountedTextarea
        label="ほかに伝えたいこと"
        value={note}
        onChange={setNote}
        max={NOTE_MAX}
        hint="書かなくてもおくれます。"
      />
      {failed && (
        <p className="resident-error" role="alert">
          {residentFormMessages.send_failed}
        </p>
      )}
      {/* 最後の答えの2回押しの2回目が、画面の大きさによってはこのボタンに当たるので、切り替えの直後は止める */}
      <button
        className="resident-primary"
        type="submit"
        disabled={submitting || !hydrated || stepLocked}
      >
        これでおくる
      </button>
      <div className="resident-subactions">
        {back}
        {quit}
      </div>
    </form>
  );
}
