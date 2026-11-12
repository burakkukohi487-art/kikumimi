import type { NextConfig } from "next";

// ブラウザは Next.js とだけ通信し、/api/* をここで FastAPI へ転送する(R1)。
// 同一オリジンになるので、Cookie を SameSite=Lax のまま使え、CORS の設定もいらない。
// rewrites は next build の時点で確定するため、BACKEND_URL はビルド時にも渡す(Dockerfile の ARG)。
const backendUrl = process.env.BACKEND_URL ?? "http://localhost:8000";

const nextConfig: NextConfig = {
  // create-next-app の既定では cacheComponents が有効だが、使わない。
  // 画面は毎回、端末やログインの状態で振り分けるので、状態をキャッシュすると
  // 承認や切り替えの後も古い画面へ移動してしまう。Cookie を読む画面をすべて
  // Suspense で囲う必要もなくなる。
  cacheComponents: false,
  async rewrites() {
    return [
      {
        source: "/api/:path*",
        destination: `${backendUrl}/api/:path*`,
      },
    ];
  },
};

export default nextConfig;
