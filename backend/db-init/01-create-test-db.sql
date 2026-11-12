-- 自動試験の専用 DB。試験は毎回すべてのテーブルを空にするので、デモの DB とは分ける。
-- MySQL の公式イメージが初回の起動時にだけ実行する(既存のボリュームでは実行されない)。
CREATE DATABASE IF NOT EXISTS kikumimi_test
  CHARACTER SET utf8mb4
  COLLATE utf8mb4_0900_ai_ci;

-- アプリのユーザーは MYSQL_USER で作られ、MYSQL_DATABASE にしか権限がないので、試験の DB にも与える。
-- ユーザー名は compose.yaml の既定値に合わせる。変えた場合はこの行も直す。
GRANT ALL PRIVILEGES ON kikumimi_test.* TO 'kikumimi'@'%';
FLUSH PRIVILEGES;
