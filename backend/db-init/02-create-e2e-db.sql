-- 画面の試験(Playwright)専用の DB。試験は毎回たくさんの管理者やグループを作るので、
-- 手で画面を試すときの DB(kikumimi)とは分けて、そちらを試験のデータで埋めないようにする。
-- MySQL の公式イメージが初回の起動時にだけ実行する。既存のボリュームでは実行されないので、
-- その場合は specs/001-admin-auth/quickstart.md の「自動試験」の手順でこのファイルを一度だけ流す。
CREATE DATABASE IF NOT EXISTS kikumimi_e2e
  CHARACTER SET utf8mb4
  COLLATE utf8mb4_0900_ai_ci;

-- アプリのユーザーは MYSQL_DATABASE にしか権限がないので、この DB にも与える。
-- ユーザー名は compose.yaml の既定値に合わせる。変えた場合はこの行も直す。
GRANT ALL PRIVILEGES ON kikumimi_e2e.* TO 'kikumimi'@'%';
FLUSH PRIVILEGES;
