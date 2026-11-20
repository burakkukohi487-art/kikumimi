import Link from "next/link";

import { AuthForm } from "@/components/AuthForm";
import { DeviceInUseGuide } from "@/components/DeviceInUseGuide";
import { safeNext } from "@/lib/auth";
import { isLoginReason } from "@/lib/auth-path";
import { getDeviceState, isDeviceInUse } from "@/lib/device";
import { adminMessage } from "@/lib/messages";

/** 管理者のログイン画面。 */
export default async function LoginPage({ searchParams }: PageProps<"/admin/login">) {
  const { next, reason } = await searchParams;
  const device = await getDeviceState();
  const dest = safeNext(typeof next === "string" ? next : undefined);
  const registerHref =
    dest === "/admin" ? "/admin/register" : `/admin/register?next=${encodeURIComponent(dest)}`;

  return (
    <main className="admin admin-centered">
      <h1>管理者ログイン</h1>
      {/* 操作の途中で移されたとき、なぜログイン画面なのかを伝える。決まった理由だけを出す */}
      {isLoginReason(reason) && (
        <p className="admin-notice" role="status">
          {adminMessage(reason)}
        </p>
      )}
      {isDeviceInUse(device) ? (
        <DeviceInUseGuide device={device} />
      ) : (
        <AuthForm endpoint="/api/auth/login" submitLabel="ログイン" next={dest} />
      )}
      <p>
        アカウントがない方は <Link href={registerHref}>アカウントを登録する</Link>
      </p>
    </main>
  );
}
