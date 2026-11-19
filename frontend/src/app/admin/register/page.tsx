import Link from "next/link";

import { AuthForm } from "@/components/AuthForm";
import { safeNext } from "@/lib/auth";

/** 管理者のアカウント登録画面。 */
export default async function RegisterPage({ searchParams }: PageProps<"/admin/register">) {
  const { next } = await searchParams;
  const dest = safeNext(typeof next === "string" ? next : undefined);
  const loginHref =
    dest === "/admin" ? "/admin/login" : `/admin/login?next=${encodeURIComponent(dest)}`;

  return (
    <main className="admin admin-centered">
      <h1>アカウント登録</h1>
      <AuthForm endpoint="/api/auth/register" submitLabel="登録する" next={dest} />
      <p>
        登録済みの方は <Link href={loginHref}>ログイン</Link>
      </p>
    </main>
  );
}
