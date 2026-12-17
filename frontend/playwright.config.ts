import { defineConfig, devices } from "@playwright/test";

/**
 * 画面の試験の設定。
 *
 * `docker compose --profile e2e up` で起動した試験専用のアプリ(http://localhost:3100)に対して実行する。
 * 試験は管理者とグループを大量に作るので、手で試すときのアプリ(:3000)とは DB を分けている。
 * 試験ごとに固有の管理者とグループを API で作るので、並列に動かしても状態は混ざらない。
 */
export default defineConfig({
  testDir: "./e2e",
  fullyParallel: true,
  forbidOnly: !!process.env.CI,
  retries: 0,
  reporter: [["list"], ["html", { open: "never" }]],
  use: {
    baseURL: process.env.E2E_BASE_URL ?? "http://localhost:3100",
    trace: "retain-on-failure",
    locale: "ja-JP",
  },
  projects: [
    {
      name: "desktop",
      use: { ...devices["Desktop Chrome"] },
    },
    {
      // 利用者はスマホで使うので、その画面幅とタッチ操作でも確かめる。
      // Pixel 7 は Chromium で動くので、入れるブラウザを増やさずに済む
      name: "mobile",
      use: { ...devices["Pixel 7"] },
    },
  ],
});
