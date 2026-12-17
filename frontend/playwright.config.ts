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
      // 施設では利用者にタブレットを渡すことを想定するので、その画面幅でも確かめる
      name: "tablet",
      use: { ...devices["Desktop Chrome"], viewport: { width: 768, height: 1024 }, hasTouch: true },
    },
  ],
});
