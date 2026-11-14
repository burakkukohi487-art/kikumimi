"use client";

import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";

import { api, ApiError } from "@/lib/api";
import { useHydrated } from "@/lib/hydration";
import { adminMessage } from "@/lib/messages";
import type { Group } from "@/lib/types";

/** グループ作成のフォーム。作成後はそのグループの画面へ移動する。 */
export function CreateGroupForm() {
  const router = useRouter();
  const [name, setName] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const hydrated = useHydrated();

  async function onSubmit(event: FormEvent) {
    event.preventDefault();
    setSubmitting(true);
    setError(null);
    try {
      const group = await api<Group>("/api/groups", { body: { name } });
      router.push(`/admin/groups/${group.id}`);
    } catch (e) {
      setError(adminMessage(e instanceof ApiError ? e.code : "unknown_error"));
      setSubmitting(false);
    }
  }

  return (
    <form className="admin-form" onSubmit={onSubmit}>
      <label>
        グループ名
        <input
          className="admin-input"
          disabled={!hydrated}
          required
          maxLength={50}
          value={name}
          onChange={(e) => setName(e.target.value)}
          placeholder="例: ひだまりホーム 2階"
        />
      </label>
      {error && (
        <p className="admin-error" role="alert">
          {error}
        </p>
      )}
      <button className="admin-button" type="submit" disabled={submitting || !hydrated}>
        作成する
      </button>
    </form>
  );
}
