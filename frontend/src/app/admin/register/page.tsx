import Link from "next/link";

import { AuthForm } from "@/components/AuthForm";
import { DeviceInUseGuide } from "@/components/DeviceInUseGuide";
import { safeNext } from "@/lib/auth";
import { getDeviceState, isDeviceInUse } from "@/lib/device";

/** 管理者のアカウント登録画面。利用者として利用中の端末では登録させない(FR-044)。 */
export default async function RegisterPage({ searchParams }: PageProps<"/admin/register">) {
  const { next } = await searchParams;
  const device = await getDeviceState();
  const dest = safeNext(typeof next === "string" ? next : undefined);
  const loginHref =
    dest === "/admin" ? "/admin/login" : `/admin/login?next=${encodeURIComponent(dest)}`;

  return (
    <main className="admin admin-centered">
      <h1>アカウント登録</h1>
      {isDeviceInUse(device) ? (
        <DeviceInUseGuide device={device} />
      ) : (
        <AuthForm endpoint="/api/auth/register" submitLabel="登録する" next={dest} />
      )}
      <p>
        登録済みの方は <Link href={loginHref}>ログイン</Link>
      </p>
    </main>
  );
}
