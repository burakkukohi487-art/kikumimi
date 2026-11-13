import type { Metadata, Viewport } from "next";

import "./globals.css";

/** ブラウザのタブや共有のときに表示する、サイトの名前と説明。 */
export const metadata: Metadata = {
  title: "kikumimi",
  description: "話し相手と見守りの kikumimi",
};

/** スマホやタブレットで、画面の幅に合わせて表示する。拡大は妨げない(利用者が文字を大きくできるように)。 */
export const viewport: Viewport = {
  width: "device-width",
  initialScale: 1,
};

/**
 * すべての画面の共通の枠。
 *
 * Web フォントは使わず端末の日本語フォントで表示する。展示会の LAN など外部に
 * つながらない環境でも、ビルドと表示が外部サービスに依存しないようにするため。
 */
export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="ja">
      <body>{children}</body>
    </html>
  );
}
