"use client";

import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";

import { notifyAccountChanged } from "@/lib/account-channel";
import { api, ApiError } from "@/lib/api";
import { useHydrated } from "@/lib/hydration";
import { adminMessage } from "@/lib/messages";
import { nameLength } from "@/lib/text";

// 管理者の名前の上限(FR-043)。backend の検証と同じ値にする
const MAX_NAME_LENGTH = 20;
// パスワードの長さ(FR-003)。backend の検証と同じ値にする
const MIN_PASSWORD_LENGTH = 8;
const MAX_PASSWORD_LENGTH = 128;

type Props = {
  /** 呼ぶ API。ログインと登録で入力欄は同じなので、1つの部品で扱う。 */
  endpoint: "/api/auth/login" | "/api/auth/register";
  submitLabel: string;
  /** 成功後の移動先。サーバー側で `safeNext` を通した値を渡す。 */
  next: string;
};

/**
 * メールアドレスとパスワードの入力フォーム。登録では名前(ニックネーム)も入力する。
 *
 * ログインの失敗では、どちらが誤りかを明かさない文言だけを出す(FR-005)。
 */
export function AuthForm({ endpoint, submitLabel, next }: Props) {
  const router = useRouter();
  const isRegister = endpoint === "/api/auth/register";
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const hydrated = useHydrated();

  async function onSubmit(event: FormEvent) {
    event.preventDefault();
    // maxLength を使わず、ここで backend と同じ数え方で確かめる(lib/text.ts)
    if (isRegister && nameLength(name) > MAX_NAME_LENGTH) {
      setError(adminMessage("name_too_long"));
      return;
    }
    // パスワードも同じく、文字(コードポイント)で数える backend に合わせる。前後の空白は
    // パスワードの一部なので除かない。ログインでは長さを確かめない(誤りは照合で分かる)
    if (isRegister) {
      const length = Array.from(password).length;
      if (length < MIN_PASSWORD_LENGTH) {
        setError(adminMessage("password_too_short"));
        return;
      }
      if (length > MAX_PASSWORD_LENGTH) {
        setError(adminMessage("password_too_long"));
        return;
      }
    }
    setSubmitting(true);
    setError(null);
    try {
      await api(endpoint, {
        body: isRegister ? { name, email, password } : { email, password },
        // ログイン画面そのものなので、401 で移動し直さない
        redirectOnUnauthenticated: false,
      });
      // 別のアカウントの画面を開いたままのタブがあれば、切り替わったことを知らせる
      notifyAccountChanged();
      router.replace(next);
      router.refresh();
    } catch (e) {
      setError(adminMessage(e instanceof ApiError ? e.code : "unknown_error"));
      setSubmitting(false);
    }
  }

  return (
    <form className="admin-form" onSubmit={onSubmit}>
      {isRegister && (
        <>
          <label>
            名前(ニックネーム)
            <input
              className="admin-input"
              disabled={!hydrated}
              type="text"
              autoComplete="nickname"
              required
              aria-describedby="name-note"
              value={name}
              onChange={(e) => setName(e.target.value)}
            />
          </label>
          {/* 名前は重複を許すので、見分けにくくならないよう登録する人に確かめてもらう(FR-043) */}
          <p id="name-note" className="admin-muted">
            名前は、同じグループの他の管理者に表示されます。見分けやすいよう、同じグループに同じ名前の人がいないか確かめてください。
          </p>
        </>
      )}
      <label>
        メールアドレス
        <input
          className="admin-input"
          disabled={!hydrated}
          type="email"
          autoComplete="email"
          required
          value={email}
          onChange={(e) => setEmail(e.target.value)}
        />
      </label>
      <label>
        パスワード
        <input
          className="admin-input"
          disabled={!hydrated}
          type="password"
          autoComplete={endpoint === "/api/auth/login" ? "current-password" : "new-password"}
          required
          value={password}
          onChange={(e) => setPassword(e.target.value)}
        />
      </label>
      {endpoint === "/api/auth/register" && (
        <p className="admin-muted">パスワードは8文字以上にしてください。</p>
      )}
      {error && (
        <p className="admin-error" role="alert">
          {error}
        </p>
      )}
      <button className="admin-button" type="submit" disabled={submitting || !hydrated}>
        {submitLabel}
      </button>
    </form>
  );
}
