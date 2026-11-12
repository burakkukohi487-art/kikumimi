import Link from "next/link";

import { AuthForm } from "@/components/AuthForm";
import { safeNext } from "@/lib/auth";

/** 管理者のログイン画面。 */
export default async function LoginPage({ searchParams }: PageProps<"/admin/login">) {
  const { next } = await searchParams;
  const dest = safeNext(typeof next === "string" ? next : undefined);
  const registerHref =
    dest === "/admin" ? "/admin/register" : `/admin/register?next=${encodeURIComponent(dest)}`;

  return (
    <main className="admin">
      <h1>管理者ログイン</h1>
      <AuthForm endpoint="/api/auth/login" submitLabel="ログイン" next={dest} />
      <p>
        アカウントがない方は <Link href={registerHref}>アカウントを登録する</Link>
      </p>
    </main>
  );
}
