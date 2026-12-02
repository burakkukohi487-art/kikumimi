---

description: "管理者認証と所属管理の実装タスク"
---

# Tasks: 管理者認証と所属管理

**Input**: `specs/001-admin-auth/` の設計ドキュメント

**Prerequisites**: [plan.md](./plan.md)、[spec.md](./spec.md)、[research.md](./research.md)、[data-model.md](./data-model.md)、[contracts/api.md](./contracts/api.md)、[contracts/screens.md](./contracts/screens.md)、[quickstart.md](./quickstart.md)

**Tests**: plan.md の「テスト方針」で自動試験を定めているため、試験のタスクを含める。各ストーリーの試験を先に書き、失敗することを確かめてから実装する。

**Organization**: ユーザーストーリーごとに分け、各ストーリーを単独で実装して試験できるようにする。

## Format: `[ID] [P?] [Story] Description`

- **[P]**: 並列に実行できる(別のファイルで、未完了のタスクに依存しない)
- **[Story]**: 対応するユーザーストーリー(US1〜US5)
- パスはリポジトリのルートからの相対パス

## 全タスク共通の決まり

- **コメント**: `CLAUDE.md` に従う。Python は Google スタイルの docstring、TypeScript の公開関数とコンポーネントは TSDoc、コメントは「なぜ」を書く。
- **コミット**: Conventional Commits で、日本語のメッセージにする。1タスク ≒ 1コミットを目安とする。
- **エラー応答**: すべて `{ "error": { "code": "..." } }` の形にする。表示する文言は frontend が持つ。
- **権限の判定**: `backend/app/deps.py` に集約し、画面の分岐に頼らない(FR-033)。
- **時刻**: `backend/app/clock.py` の関数から取得し、`datetime.now()` を直接呼ばない。

---

## Phase 1: Setup (Shared Infrastructure)

**Purpose**: モノレポと docker compose の土台を作る

- [X] T001 `.gitignore` を作成し、`.env`、`node_modules/`、`.next/`、`.venv/`、`__pycache__/`、`.pytest_cache/`、`.ruff_cache/`、`frontend/playwright-report/`、`frontend/test-results/` を除外する
- [X] T002 `backend/pyproject.toml` と `backend/uv.lock` を uv で作成する。Python 3.13、FastAPI 0.162、SQLAlchemy 2.1、Alembic 1.20、PyMySQL 1.2、argon2-cffi 25.1、pydantic-settings、`pydantic[email]`、uvicorn を依存に、pytest、httpx、ruff を開発用の依存にして、ruff の設定も書く
- [X] T003 [P] `create-next-app` で Next.js 16.4.5(App Router、TypeScript、ESLint、`src/` ディレクトリ)を `frontend/` に作成する。`frontend/package.json` で TypeScript 5.9.3 を固定し(R16)、React 19.3、qrcode 1.5、`@types/qrcode`、`@playwright/test` を追加して、`frontend/package-lock.json` を含める
- [X] T004 [P] `env.example` に `DATABASE_URL`、`TEST_DATABASE_URL`、`APP_BASE_URL`、`COOKIE_SECURE`、`BACKEND_URL`、`DEVICE_TTL_MINUTES`、MySQL の認証情報を、用途の説明とともに記載する。`DEVICE_TTL_MINUTES` は、施設では空にし、展示では `30` にする旨を書く。実利用では HTTPS と `COOKIE_SECURE=true` が必須である旨も書く(R12)
- [X] T005 `backend/Dockerfile` を作成する。`docker compose exec backend uv run pytest` と `uv run ruff check .` が動くよう、開発用の依存と `tests/` をイメージに含める。起動コマンドは `alembic upgrade head` の後に uvicorn を起動する(R14)
- [X] T006 `frontend/Dockerfile` と `frontend/next.config.ts` を作成する。`/api/:path*` を `BACKEND_URL` へ転送する rewrites を設定する(R1)。転送先は `next build` の時点で確定するため、`BACKEND_URL` をビルド引数でも受け取る。`docker compose exec frontend npm run lint` と `npx tsc --noEmit` が動くよう、開発用の依存とソースをイメージに残す
- [X] T007 `compose.yaml` と `backend/db-init/01-create-test-db.sql` を作成する。`db`(MySQL 8.4、`utf8mb4`、ヘルスチェックあり、名前付きボリューム)、`backend`(`db` の healthy を待つ)、`frontend`(ポート 3000 のみ公開)を定義する。quickstart は `.env` を作らずに起動するので、環境変数に `${VAR:-既定値}` の既定値を与える。backend には `DATABASE_URL`、`TEST_DATABASE_URL`(既定値は `kikumimi_test` の DB)、`APP_BASE_URL`、`COOKIE_SECURE`、`DEVICE_TTL_MINUTES`(既定値は空) を、frontend には `BACKEND_URL` を渡す。SQL では試験専用の DB(`kikumimi_test`)を作り、アプリのユーザーに権限を与える

**Checkpoint**: `docker compose up --build -d` で `db`、`backend`、`frontend` が起動する

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: すべてのユーザーストーリーが依存する DB、認証の部品、試験の土台を作る

**⚠️ CRITICAL**: このフェーズが終わるまで、ユーザーストーリーの作業は始められない

- [X] T008 [P] `backend/app/config.py` に pydantic-settings の設定を実装する。`DATABASE_URL`、`APP_BASE_URL`、`COOKIE_SECURE`(開発と展示会の LAN では false、R12)、`DEVICE_TTL_MINUTES`(空なら期限なし、正の整数なら端末の有効期間の分数、R5)を読み込む
- [X] T009 [P] `backend/app/clock.py` に UTC の現在時刻を返す `utcnow()` を実装する。試験で差し替えられるようにする。DB の `DATETIME` に合わせて、タイムゾーンなしの UTC を返す
- [X] T010 `backend/app/db.py` に engine とリクエストごとの Session を返す `get_db` を実装する。engine は `isolation_level="READ COMMITTED"` にし、理由をコメントに残す(MySQL 既定の REPEATABLE READ では、ログインの確認などで先に読んだスナップショットのまま判定が進み、行ロックを待った後も最新の同名やオーナー数が見えないため)
- [X] T011 `backend/app/models.py` に data-model.md の全テーブルを定義する。ID は `CHAR(36)` の UUIDv4、日時は UTC、文字コードは `utf8mb4` とする。主な制約は次のとおり: `admins.email` は `VARCHAR(254)` の UNIQUE、`admins.password_hash` は `VARCHAR(255)`、`admin_sessions.token_hash` は `CHAR(64)` の UNIQUE、`care_groups.name` は `VARCHAR(50)`、`memberships` は `(group_id, admin_id)` の複合 PK で `role` は `ENUM('owner','member')`、`group_entries.kind` は `ENUM('resident','admin')` で `(group_id, kind)` の UNIQUE、`group_entries.entry_token` は `VARCHAR(43)` の UNIQUE、`group_entries.code` は `CHAR(6) NULL` の UNIQUE、`group_entries.failed_attempts` は `TINYINT` で既定0、`group_entries.disabled_reason` は `ENUM('manual','too_many_failures') NULL`、`residents.name` は `VARCHAR(20)` で照合順序 `utf8mb4_bin`、`(group_id, name)` の UNIQUE、`devices.token_hash` は `CHAR(64)` の UNIQUE、`devices.resident_id` は NULL 可の UNIQUE、`devices.last_entry_id` は NOT NULL、`devices.expires_at` は `DATETIME NULL`(NULL は期限なし)、`join_requests.status` は `ENUM('pending','approved','rejected')`、`name_requests.status` は `ENUM('pending','approved','rejected','withdrawn')`、`name_requests.acknowledged_at` は NULL 可とする
- [X] T012 `backend/alembic.ini`、`backend/alembic/env.py`、`backend/alembic/versions/0001_initial.py` を作成する。T011 の全テーブルを作るマイグレーションを書き、`utf8mb4_bin` の照合順序を明示する
- [X] T013 [P] `backend/app/security.py` を実装する。Argon2id のハッシュと検証(argon2-cffi の既定値)、未登録のメールアドレス用のダミー検証(R3)、`secrets.token_urlsafe(32)` のトークンと SHA-256 ハッシュ、128ビットの入口トークン(`token_urlsafe(16)`)、`secrets` による `[a-z0-9]{6}` のコード生成(FR-010)を含める
- [X] T014 [P] `backend/app/errors.py` に `ApiError(status, code)` を実装する。contracts/api.md のエラーコードを定数にする
- [X] T015 `backend/app/main.py` に FastAPI アプリを作成する。`ApiError`、`RequestValidationError`(422 `validation_error`)、未定義のパス(404 `not_found`)、405 のハンドラーで、エラーの形を統一する。本文を受け取る更新系 API は、`Content-Type: application/json` 以外を 422 `validation_error` で拒否する(R13)。ルーターは各ストーリーで登録する
- [X] T016 `backend/app/deps.py` に権限の判定を実装する。`current_admin`(401 `not_authenticated`、期限切れも同じ)、`membership`(所属していないグループは存在の有無にかかわらず 404 `not_found`、R8)、`owner_membership`(403 `owner_required`)、`current_device`(401 `device_not_found`。`expires_at` を過ぎた端末も同じ)。Cookie 名は `kikumimi_admin` と `kikumimi_device` とする
- [X] T017 `backend/tests/conftest.py` を作成する。`TEST_DATABASE_URL` の DB 名が `_test` で終わらなければ、試験を始めずに停止する(誤ってデモのデータを消さないため)。アプリの `get_db` を試験用の Session に差し替え、専用の DB に `alembic upgrade head` を適用し、試験ごとに全テーブルを空にする(トランザクションで包んで戻す方式は使わない)。時刻を差し替える fixture、TestClient、管理者とグループと利用者を作る補助関数を用意する
- [X] T018 `backend/tests/test_permissions.py` にパラメータ化の土台を作成する。「未ログイン、非所属、申請中、メンバー、オーナー、端末のみ」の権限と期待するステータスの表を持ち、`app.routes` の API のうち表にないものがあれば失敗する試験を含める。行は各ストーリーで追加する
- [X] T019 [P] `frontend/src/lib/api.ts`(ブラウザ用)と `frontend/src/lib/server-api.ts`(SSR 用)を作成する。SSR 用は `BACKEND_URL` へ Cookie を付けて問い合わせ、`cache: "no-store"` にする。どちらもエラーを `{status, code}` の形に変換する。ブラウザ用は 401 `not_authenticated` を受け取ったら `/admin/login?next=<現在のパス>` へ移動する(操作中にログインが切れた場合に、ログイン後に元の画面へ戻すため)
- [X] T020 [P] `frontend/src/lib/messages.ts` にエラーコードと文言の対応を作成する。利用者向けは contracts/screens.md の文言を使う: 「コードをもう一度確かめてみましょう」(`invalid_code`)、「職員さんに伝えましょう」(`code_unavailable`)、「職員さんが確認しています。少しお待ちください」(確認待ち)、「同じお名前の方がいらっしゃるようです。フルネームやあだ名で教えてください」(却下)
- [X] T021 [P] `frontend/src/app/layout.tsx`、`frontend/src/app/globals.css`、`frontend/src/app/not-found.tsx` を作成する。`lang="ja"` を指定し、利用者画面の基準(本文24px以上、ボタンの高さ64px以上)を CSS のクラスにする。`not-found.tsx` にはグループの有無がわかる情報を出さない
- [X] T022 [P] `frontend/playwright.config.ts` と `frontend/e2e/helpers.ts` を作成する。`baseURL` を `http://localhost:3000` とし、Chromium のデスクトップとタブレットの画面幅(768×1024)の2プロジェクトを定義する。補助関数は固有のメールアドレスとグループを API で作り、試験の間で状態を共有しない

**Checkpoint**: 土台が完成し、`docker compose exec backend uv run pytest` が実行できる

---

## Phase 3: User Story 1 - 管理者の登録と管理グループの作成 (Priority: P1) 🎯 MVP

**Goal**: 管理者がメールアドレスとパスワードで登録、ログイン、ログアウトし、自分がオーナーのグループを作成できる

**Independent Test**: 新しいメールアドレスで登録し、グループを作成してログアウトした後、再ログインして同じグループが表示されることを確認する

### Tests for User Story 1 ⚠️

- [X] T023 [P] [US1] `backend/tests/test_auth.py` を作成する。登録の検証(メールアドレスの形式、小文字への正規化、重複で 409 `email_taken`、パスワードの8〜128文字)、未登録と誤ったパスワードで同じ 401 `invalid_credentials`、ログアウト後の無効化、時刻の差し替えによる7日の期限、DB にハッシュのみが保存されること、JSON 以外の本文の拒否(R13)を確認する
- [X] T024 [P] [US1] `backend/tests/test_groups.py` を作成する。グループ名の前後の空白の除去と1〜50文字、作成者がオーナーになること、利用者用コードありと管理者用コードなしの `group_entries` が同時に作られること、`GET /api/groups` と `GET /api/groups/{id}`、複数所属を確認する
- [X] T025 [P] [US1] `backend/tests/test_permissions.py` の表に、auth、`/api/groups`、`/api/groups/{id}`、`GET /api/groups/{id}/entries` の行を追加する。メンバーの応答に `admin` が含まれないことも確認する
- [X] T026 [P] [US1] `frontend/e2e/admin-auth.spec.ts` を作成する。登録、ログイン、失敗の表示、ログアウト、未ログイン時の `/admin/login?next=...` への移動とログイン後の復帰、`next` に外部 URL(`//evil.example` など)を渡しても外へ移動しないこと、画面を開いた後にログインの Cookie を消して操作するとログイン画面へ移動し、ログイン後に元の画面へ戻ることを確認する

### Implementation for User Story 1

- [X] T027 [US1] `backend/app/schemas.py` に認証、グループ、入口の表示のスキーマを定義する。`email` は `EmailStr` で最大254文字として小文字に正規化し、`password` は8〜128文字、グループの `name` は前後の空白を除いて1〜50文字とする
- [X] T028 [US1] `backend/app/services/entries.py` に、グループ作成時の入口の作成(利用者用はコードあり、管理者用はコードなし)と、状態(`not_issued`、`active`、`expired`、`disabled`)と URL(`{APP_BASE_URL}/e/<token>`、`{APP_BASE_URL}/admin/e/<token>`)の導出を実装する。コードの生成は `code` の UNIQUE 違反のときに再生成する
- [X] T029 [US1] `backend/app/services/memberships.py` にグループの作成を実装する。グループ、オーナーの所属、入口2行を同じトランザクションで作る(FR-007、FR-014)
- [X] T030 [US1] `backend/app/routers/auth.py` に register、login、logout、me を実装する。Cookie は HttpOnly、SameSite=Lax、Secure は `COOKIE_SECURE` に従い、Max-Age は7日とする。未登録のメールアドレスでもダミーの検証を行い(R3)、同時登録の UNIQUE 違反も 409 `email_taken` にする
- [X] T031 [US1] `backend/app/routers/groups.py` に `GET /api/groups`、`POST /api/groups`、`GET /api/groups/{id}` を実装する
- [X] T032 [US1] `backend/app/routers/entries.py` に `GET /api/groups/{id}/entries` を実装し(`admin` はオーナーにのみ含める)、`backend/app/main.py` に auth、groups、entries のルーターを登録する
- [X] T033 [US1] `frontend/src/lib/auth.ts` を作成する。`next` をサイト内の相対パスのみ受け付ける `safeNext`(`/` で始まり、`//` と `/\` で始まらない)と、SSR で未ログインなら `/admin/login?next=<元のパス>` へ移動する `requireAdmin(path)` を実装する
- [X] T034 [US1] `frontend/src/app/admin/login/page.tsx` と `frontend/src/app/admin/register/page.tsx` を作成する。ログイン失敗では、どちらが誤っているかを明かさない文言を表示し、ログイン後は `safeNext` の先へ移動する
- [X] T035 [P] [US1] `frontend/src/app/admin/page.tsx` と `frontend/src/components/LogoutButton.tsx` を作成する。グループの一覧を表示し、所属がなければグループの作成と、招待された入口からの参加を案内する
- [X] T036 [P] [US1] `frontend/src/app/admin/groups/new/page.tsx` を作成する。作成後は `/admin/groups/[id]` へ移動する
- [X] T037 [P] [US1] `frontend/src/app/admin/groups/[id]/page.tsx` を作成する。グループ名と招待コードの画面へのリンクを表示し、API が 404 を返したら `notFound()` を呼ぶ。401 は `requireAdmin` でログイン画面へ移動する
- [X] T038 [P] [US1] `frontend/src/app/admin/groups/[id]/invites/page.tsx` を作成する。この時点では利用者用の入口のリンクとコードを表示する。発行、無効化、QR は US4 で追加する

**Checkpoint**: US1 が単独で動き、利用者用の入口とコードを画面で確認できる

---

## Phase 4: User Story 2 - 利用者の利用開始と端末の記憶 (Priority: P1)

**Goal**: 利用者がパスワードなしで利用を始め、登録した端末では次回から入力なしで使え、切り替えもできる

**Independent Test**: 用意したグループの入口を開いて利用を開始し、ブラウザを閉じて開き直しても入力なしで同じ利用者として利用者画面が表示されることを確認する

### Tests for User Story 2 ⚠️

- [X] T039 [P] [US2] `backend/tests/test_residents.py` を作成する。ユーザー名の正規化(全角を含む前後の空白の除去、NFC)、1〜20文字(コードポイント)、「たろう」と「太郎」が別の名前であること、登録で 201 と端末の Cookie(HttpOnly、400日)、`GET /api/device` の各状態、touch で期限が延びること、switch で登録が解除され利用者は残ること、登録済みの端末で 409 `device_busy`、名前の形式の誤りは入力ミスに数えないことを確認する。`DEVICE_TTL_MINUTES` を設定した場合について、時刻の差し替えで、作成から期間を過ぎると `none` と 401 になること、touch をくり返しても期間が延びないこと、Cookie の Max-Age が残りの期間を超えないこと、期限切れの端末から入力すると新しい端末が作られることを確認する。設定しない場合は期限がないことも確認する(FR-019、US2 の受け入れシナリオ7)
- [X] T040 [P] [US2] `backend/tests/test_entries.py` を作成する。入口からの入力について、大文字の小文字化、形式の異なるコードも `invalid_code` になること、管理者用のコードと他のグループのコードが入力ミスになること、連続5回目で 409 `code_unavailable` になり正しいコードも受け付けないこと、入力ミスの回数が DB に残ること、成功で回数が0に戻ること、無効な間は回数に数えないこと、同名への申請は入力ミスに数えないこと、存在しない入口と種別の違う入口が 404 `not_found` になること、応答にグループ名が含まれないことを確認する
- [X] T041 [P] [US2] `backend/tests/test_concurrency.py` を作成する。別々のスレッドと Session で、同時の入力ミスが正しく数えられることと、同じ名前の同時登録で利用者が1人しか作られず、残りが申請になること、同じ端末から別々の名前を同時に送信しても利用者と申請が合わせて1件しかできないことを確認する(FR-018、FR-020、FR-035)
- [X] T042 [P] [US2] `backend/tests/test_permissions.py` の表に、`/api/entries/{token}`、`/api/entries/{token}/resident`、`GET /api/device`、touch、switch の行を追加する
- [X] T043 [P] [US2] `frontend/e2e/resident-start.spec.ts` を作成する。入力、誤りの表示、エラー後もユーザー名が残ること、再訪で入力なしかつ5秒以内に `/home` が表示されること(SC-003)、1分以内に開始できること(SC-002)、切り替えと取り消し、入口以外と存在しない入口で同じ案内が出て入力欄がないことを確認する
- [X] T044 [P] [US2] `frontend/e2e/resident-a11y.spec.ts` を作成する。`/`、`/e/[token]`、`/home` について、本文の実寸が24px以上、ボタンの高さが64px以上、主な操作が1つ、開始の入力欄が2つのみ、タブレットの画面幅で横にはみ出さないことを確認する(FR-022、FR-023)

### Implementation for User Story 2

- [X] T045 [US2] `backend/app/schemas.py` に利用者の入力と端末の応答のスキーマを追加する。`name` は Unicode NFC に正規化して前後の空白(全角を含む)を除き、1〜20文字を検証する(R10)。`code` は形式で 422 にせず文字列のまま受け取る。形式の誤りも入力ミスに数えるためである
- [X] T046 [US2] `backend/app/services/entries.py` に、`SELECT ... FOR UPDATE` でロックした入口に対するコードの照合を実装する。入力を小文字にして比較し、有効でなければ 409 `code_unavailable`、不一致なら回数を増やして5回目に `code` を NULL、`disabled_reason` を `too_many_failures` にする(FR-035)。**回数の更新はエラーを返す前に commit する**(エラーの応答でロールバックされると回数が消えるため)。一致したら回数を0に戻す
- [X] T047 [US2] `backend/app/services/entries.py` に利用者の入力の処理を実装する。順序は名前の検証、入口の行のロック、端末が登録済みまたは確認待ちなら 409 `device_busy`(入力ミスに数えない)、T046 の照合、同名の確認とする。端末の確認は必ずロックの中で行う(同じ端末から同時に送信されても、利用者や申請が重複しないようにするため)。同名がなければ利用者を作成して端末に結びつけ、同名があれば `name_requests` に申請を作る。端末がないか期限を過ぎていれば、トークンを発行して新しく作成し、`last_entry_id` を今回の入口にする(R4)。`DEVICE_TTL_MINUTES` を設定していれば、`expires_at` を作成時刻にその分を足した値にする。あとから延長しない(R5)
- [X] T048 [US2] `backend/app/services/requests.py` に端末の状態の判定を実装する。data-model.md の順(none、registered、pending、rejected、unregistered)で判定し、`expires_at` を過ぎた端末は `none` にする。確認待ちと却下の応答に既存の利用者の情報を含めない(FR-030)
- [X] T049 [US2] `backend/app/routers/entries.py` に `GET /api/entries/{token}`(`{kind}` のみ返す)と `POST /api/entries/{token}/resident` を実装する。応答は contracts/api.md の表のとおりで、端末の Cookie は HttpOnly、SameSite=Lax、Max-Age は400日と `expires_at` までの残りの短いほうとする(R5)
- [X] T050 [US2] `backend/app/routers/device.py` に `GET /api/device`、`POST /api/device/touch`(Cookie の延長と `last_seen_at` の更新。Cookie は `expires_at` を超えて延長せず、`expires_at` 自体も変えない)、`POST /api/device/switch`(`resident_id` を NULL にして `{entry_token}` を返す。利用者は残す)を実装し、`backend/app/main.py` に登録する
- [X] T051 [P] [US2] `frontend/src/lib/device.ts` に、SSR での `GET /api/device` の取得と、状態から移動先を返す関数を作成する(`none` は `/`、`registered` は `/home`、`pending` は `/pending`、`rejected` と `unregistered` は `/e/[token]`)
- [X] T052 [US2] `frontend/src/app/(resident)/page.tsx` を作成し、`create-next-app` が生成した `frontend/src/app/page.tsx` を削除する。端末の状態で振り分け、`none` では職員に入口を確認する案内と管理者ログインへのリンクを表示する(入力欄は出さない)
- [X] T053 [US2] `frontend/src/app/(resident)/e/[token]/page.tsx` と `frontend/src/components/ResidentEntryForm.tsx` を作成する。入力欄はユーザー名とコードの2つのみで、グループ名は出さない。`registered` と `pending` の端末は振り分け先へ移動し、存在しない入口は `/` と同じ案内を表示する。エラーでも入力値を保持し、送信中はボタンを無効にする(二重送信を防ぐため)。`device_busy` は `/` へ移動して振り分ける
- [X] T054 [US2] `frontend/src/app/(resident)/home/page.tsx`、`frontend/src/components/SwitchResident.tsx`、`frontend/src/components/DeviceTouch.tsx` を作成する。ユーザー名を表示し、目立たない位置に「利用者を切り替える」を置いて確認を1回経てから解除する。`DeviceTouch` は表示時に touch を呼ぶ(Server Component からは Cookie を更新できないため、R5)。登録済みでない端末は、T051 の関数で状態に応じた画面へ移動する(承認で登録を失った旧端末を入力画面へ戻すため)

**Checkpoint**: US1 と US2 が動き、管理者が作ったグループで利用者が利用を始められる

---

## Phase 5: User Story 3 - 所属グループの利用者一覧の閲覧 (Priority: P2)

**Goal**: 管理者が所属グループの利用者だけを見られ、他のグループの情報は一切見えない

**Independent Test**: 2つのグループにそれぞれ利用者を登録し、各管理者で自分のグループの利用者だけが表示され、他のグループを直接開いても見えないことを確認する

### Tests for User Story 3 ⚠️

- [X] T055 [P] [US3] `backend/tests/test_groups.py` に利用者一覧の試験を追加する。ユーザー名と登録日のみを返すこと、複数のグループで混ざらないこと、利用者がいないと空の配列を返すことを確認する
- [X] T056 [P] [US3] `backend/tests/test_permissions.py` の表に `GET /api/groups/{id}/residents` の行を追加する。非所属と存在しない ID で応答が同じ 404 になること(SC-004)、端末の Cookie のみでは 401 になること(SC-005)を確認する
- [X] T057 [P] [US3] `frontend/e2e/isolation.spec.ts` を作成する。他のグループの URL で 404 の画面が出て情報が見えないこと、利用者の端末から管理画面を開くとログインを求められること、利用者として登録済みのブラウザでも管理者としてログインすれば管理画面を使えることを確認する

### Implementation for User Story 3

- [X] T058 [US3] `backend/app/routers/groups.py` に `GET /api/groups/{id}/residents` を実装する。応答は `[{id, name, created_at}]` のみとする
- [X] T059 [P] [US3] `frontend/src/components/GroupSwitcher.tsx` を作成する。所属するグループの間を移動する
- [X] T060 [US3] `frontend/src/app/admin/groups/[id]/page.tsx` に利用者一覧(ユーザー名と登録日)と `GroupSwitcher` を追加する。利用者がいないときは、利用者用招待コードで登録できることを案内する

**Checkpoint**: US1〜US3 が動き、管理者が利用者一覧で見守る流れを確認できる

---

## Phase 6: User Story 4 - 招待コードの発行と管理 (Priority: P3)

**Goal**: オーナーが管理者を招待して承認し、管理者が利用者用コードを管理できる

**Independent Test**: オーナーが管理者用コードを発行し、別の管理者2人が申請して、承認後に利用者一覧を見られること、承認前や却下後は見られないこと、無効化や期限切れの後は申請できないことを確認する

### Tests for User Story 4 ⚠️

- [X] T061 [P] [US4] `backend/tests/test_entries.py` に、コードの形式(`[a-z0-9]{6}`)、再発行で古いコードが使えなくなること、発行で回数が0に戻り `disabled_reason` が消えること、無効化、管理者用の30分の期限(時刻の差し替え)、期限切れの入力を回数に数えないこと、再発行しても入口のトークンが変わらないこと、既存の所属と利用者と端末に影響しないことの試験を追加する
- [X] T062 [P] [US4] `backend/tests/test_join_requests.py` を作成する。申請の作成、有効期限内の同じコードで2人以上の管理者が申請できること(FR-012)、未処理の重複の防止、参加済みで 200 `already_member`、承認で `member` になること、却下後の再申請、処理済みで 409 `already_decided`、コードの失効後も処理できること、他のグループの申請 ID が 404 になること、申請者に見える情報がグループ名と状態のみであることを確認する
- [X] T063 [P] [US4] `backend/tests/test_memberships.py` を作成する。権限の付与と取り消し、自分の権限の取り消し、最後のオーナーで 409 `last_owner`、所属していない管理者が 404 になることを確認する
- [X] T064 [P] [US4] `backend/tests/test_notifications.py` を作成する。`pending_join_requests` がオーナーにのみ実数でメンバーには0であること、`disabled_entries` は `too_many_failures` のみを含み、**管理者用の入口もメンバーを含む全管理者に返す**こと(FR-036)、再発行で消えることを確認する
- [X] T065 [P] [US4] `backend/tests/test_concurrency.py` に、2人のオーナーが互いの権限を同時に取り消しても1名が残ること(FR-037)と、参加申請の同時処理で最初の処理だけが有効になることの試験を追加する
- [X] T066 [P] [US4] `backend/tests/test_permissions.py` の表に、entries の issue と disable(resident、admin)、`/api/entries/{token}/join`、join-requests、members、notifications の行を追加する。申請中の管理者が利用者の情報を取得できないこと(SC-011)を確認する
- [X] T067 [P] [US4] `frontend/e2e/invites.spec.ts` を作成する。コードと QR の表示、メンバーに管理者用のコードと入口が出ないこと、発行と無効化、参加申請の承認と却下、権限の付与と取り消し、最後のオーナーの拒否の理由の表示を確認する。コード入りの入口については、開くとコードが入力済みでユーザー名だけで始められること、表示後にアドレスバーからコードが消えること、再発行と無効化の前に注意が出ることを確認する(FR-042)
- [X] T099 [US4] `backend/tests/test_entries.py` に、コード入りの入口の試験を追加する。T061 と同じファイルなので、T061 の後に行う。`prefilled_url` が利用者用にのみあり、`status` が `active` のときだけ現在のコードを含むこと、オーナーだけでなくメンバーの応答にも含まれること(FR-042)、再発行の前の `prefilled_url` のコードが `invalid_code` になり入力ミスに数えられることを確認する(FR-042)

### Implementation for User Story 4

- [X] T068 [US4] `backend/app/services/entries.py` に発行と無効化を実装する。発行は `code` を上書きし、`failed_attempts` を0、`disabled_reason` を NULL にして、管理者用のみ `expires_at` を発行から30分後にする。無効化は `code` を NULL、`disabled_reason` を `manual` にする。すでに無効な入口では何も変えず、`too_many_failures` の通知を消さない
- [X] T100 [US4] `backend/app/services/entries.py` の入口の表示に、利用者用の `prefilled_url`(`{APP_BASE_URL}/e/<token>?code=<code>`)を追加する。`status` が `active` 以外のときは `null` にする(FR-042、R17)
- [X] T069 [US4] `backend/app/routers/entries.py` に `POST /api/groups/{id}/entries/resident/issue`、`resident/disable`(所属)、`admin/issue`、`admin/disable`(オーナー)を実装する
- [X] T070 [US4] `backend/app/services/requests.py` に参加申請の作成と承認、却下を実装する。入口の行ロックの中で、コードの照合(T046)、所属の確認、未処理の申請の確認を行う。承認と却下は `UPDATE ... WHERE status='pending'` の更新件数で最初の処理だけを有効にし、承認で `member` の所属を作る
- [X] T071 [US4] `backend/app/routers/entries.py` に `POST /api/entries/{token}/join` を実装する。応答は 202 `{group_name, status:"pending"}`、200 `{group_name, status:"already_member"}`、400 `invalid_code`、409 `code_unavailable` とする。T045 と同じく、`code` はスキーマで形式を検証せず、形式の誤りも入力ミスに数える
- [X] T072 [US4] `backend/app/routers/requests.py` に `GET /api/me/join-requests`、`GET /api/groups/{id}/join-requests`(未処理のみ)、approve、reject を実装し、`backend/app/main.py` に登録する。`requestId` は必ず `{id}` のグループの中で検索する
- [X] T073 [US4] `backend/app/services/memberships.py` に役割の変更を実装する。`care_groups` の行をロックして `owner` の人数を数え、対象が最後の1名なら 409 `last_owner` を返す(FR-037)
- [X] T074 [US4] `backend/app/routers/groups.py` に `GET /api/groups/{id}/members`、`PUT /api/groups/{id}/members/{adminId}/role`、`GET /api/groups/{id}/notifications` を実装する。通知は未処理の申請と `disabled_reason = too_many_failures` の入口から導出し、専用のテーブルを作らない(R9)
- [X] T075 [P] [US4] `frontend/src/components/EntryQrCode.tsx` を作成する。`qrcode` パッケージでブラウザ内で生成し、外部サービスへ送らない(R11)
- [X] T076 [US4] `frontend/src/app/admin/groups/[id]/invites/page.tsx` に、利用者用と管理者用のリンク、QR、状態、発行、無効化、管理者用の有効期限を追加する。管理者用はオーナーにのみ表示する
- [X] T101 [US4] `frontend/src/app/admin/groups/[id]/invites/page.tsx` に、利用者用の「展示用(コード入り)」のリンクと QR を追加する。利用者用の再発行と無効化の前に、それまでのコード入りの QR が使えなくなることを確認のダイアログで表示する(FR-042、R17)
- [X] T102 [US4] `frontend/src/app/(resident)/e/[token]/page.tsx` と `frontend/src/components/ResidentEntryForm.tsx` で、`?code=` があればコードを入力済みにし、表示後に `history.replaceState` でアドレスバーからコードを消す。照合は手で入力した場合と同じにする(R17)
- [X] T077 [P] [US4] `frontend/src/app/admin/e/[token]/page.tsx` と `frontend/src/components/JoinForm.tsx` を作成する。未ログインならログイン画面へ移動して戻す。入口の種別が違えば 404 の画面を表示する。結果の表示にはグループ名以外のグループの情報を使わない
- [X] T078 [P] [US4] `frontend/src/app/admin/groups/[id]/requests/page.tsx` を作成する。オーナーには参加申請の一覧と承認、却下を表示する
- [X] T079 [P] [US4] `frontend/src/app/admin/groups/[id]/members/page.tsx` を作成する。メンバーの一覧と権限の付与、取り消しを表示し、`last_owner` の理由を表示する。403 のときは権限がないことを案内する
- [X] T080 [US4] `frontend/src/components/NotificationBanner.tsx` を作成して `frontend/src/app/admin/groups/[id]/page.tsx` に組み込む。30秒ごとに通知を再取得し(R9)、申請の画面と招待コードの画面へ案内する
- [X] T081 [US4] `frontend/src/app/admin/page.tsx` に自分の参加申請の状態(確認待ち、却下)を追加する。申請中と却下の間はグループへのリンクを出さない

**Checkpoint**: US1〜US4 が動き、展示デモが完成する。来場者がコード入りの QR から始められ、SC-008 の手順を実行できる。複数の管理者での見守りもできる

---

## Phase 7: User Story 5 - 同名の登録の確認と承認 (Priority: P3)

**Goal**: 同じ名前の入力を管理者が確認し、本人なら既存の利用者に結びつけ、別人なら別の名前の入力を案内する

**Independent Test**: 登録済みの名前を別の端末で入力して管理者に通知されることを確認し、承認すると同じ利用者として使えること、却下すると別の名前で登録できることを確認する

### Tests for User Story 5 ⚠️

- [X] T082 [P] [US5] `backend/tests/test_name_requests.py` を作成する。申請で新しい利用者が作られないこと、承認で端末が結びつき旧端末が `unregistered` になること(SC-010)、承認前に既存の利用者として使えないこと(SC-007)、却下で `rejected` になること、acknowledge で `unregistered` に戻ること、取り下げ、同じ名前への複数の申請で最後の承認だけが有効になること、処理済みで 409 `already_decided`、確認待ちと却下の応答に既存の利用者の情報がないこと(FR-030)、他のグループの申請 ID が 404 になることを確認する
- [X] T083 [P] [US5] `backend/tests/test_notifications.py` に、`pending_name_requests` が全管理者に返り、処理すると減ることの試験を追加する
- [X] T084 [P] [US5] `backend/tests/test_concurrency.py` に、同じ申請の同時処理で最初の処理だけが有効になることと、同じ利用者への別々の申請を同時に承認しても端末が1台だけ結びつくことの試験を追加する(FR-020、FR-026)
- [X] T085 [P] [US5] `backend/tests/test_permissions.py` の表に、name-requests の一覧、approve、reject と、`/api/device/withdraw`、`/api/device/acknowledge` の行を追加する
- [X] T086 [P] [US5] `frontend/e2e/name-request.spec.ts` を作成する。別のブラウザコンテキストで、申請、確認待ちの自動更新、承認、却下と案内、取り下げ、確認待ちの端末を開き直したときの表示、旧端末の解除を確認する
- [X] T087 [P] [US5] `frontend/e2e/resident-a11y.spec.ts` に `/pending` と却下の案内の画面を追加する

### Implementation for User Story 5

- [X] T088 [US5] `backend/app/services/requests.py` に同名の申請の承認と却下を実装する。`UPDATE ... WHERE status='pending'` で最初の処理だけを有効にする(FR-026)。承認では `residents` の行をロックしてから、旧端末の `resident_id` を NULL にした後で申請した端末に設定する(`resident_id` の UNIQUE に違反しない順序にするため)
- [X] T089 [US5] `backend/app/routers/requests.py` に `GET /api/groups/{id}/name-requests`(未処理のみ、`[{id, name, created_at}]`)、approve、reject を実装する。権限はオーナーとメンバーの両方とし、`requestId` は必ず `{id}` のグループの中で検索する
- [X] T090 [US5] `backend/app/routers/device.py` に `POST /api/device/withdraw` と `POST /api/device/acknowledge` を実装する。どちらも `{entry_token}` を返す。対象の申請がない場合も 200 を返し、同時に承認された場合は次の画面の振り分けに任せる
- [X] T091 [P] [US5] `frontend/src/app/(resident)/pending/page.tsx` と `frontend/src/components/PendingWatcher.tsx` を作成する。確認待ちの案内と取り下げを表示し、5秒ごとに状態を再取得して、変わったら振り分ける(R9)。確認待ちでない端末が開いた場合も、T051 の関数で移動する
- [X] T092 [P] [US5] `frontend/src/app/(resident)/e/[token]/page.tsx` と `frontend/src/components/ResidentEntryForm.tsx` に却下の案内を追加する。`rejected` の端末では、案内を入力欄とともに表示し、開き直しても消さない。送信の直前に `POST /api/device/acknowledge` を呼ぶ(後に、送信の前には呼ばず、コードの照合を通ったときに backend の `start_resident` で確認済みにする形に改めた。コードの誤りでも案内が消えてしまうため)
- [X] T093 [P] [US5] `frontend/src/app/admin/groups/[id]/requests/page.tsx` に同名の申請の一覧(名前と申請日時)と承認、却下を追加する。メンバーにも表示する

**Checkpoint**: すべてのユーザーストーリーが単独で動く

---

## Phase 8: Polish & Cross-Cutting Concerns

**Purpose**: 全体を通した確認と仕上げ

- [X] T094 [P] `frontend/e2e/demo.spec.ts` を作成する。アカウント登録、グループ作成、コード入りの入口からの利用者の開始(展示の手順)、利用者一覧での確認を通しで試し、登録からグループ作成までが3分以内であることも確認する(SC-001、SC-008)
- [X] T095 [P] `backend/tests/test_permissions.py` を見直し、`contracts/api.md` のすべての API が表にあることと、確認対象から除外した API がないことを確認する
- [X] T096 `backend/` と `frontend/` で `ruff check .`、`npm run lint`、`npx tsc --noEmit` を実行し、指摘をすべて解消する
- [X] T097 `backend/app/` と `frontend/src/` を見直し、`CLAUDE.md` のコメントの決まり(docstring、TSDoc、`TODO(kikumimi):` の形式)を満たすようにする
- [X] T098 `specs/001-admin-auth/quickstart.md` の手順をすべて実行する。起動、自動試験、`npx playwright test e2e/demo.spec.ts --repeat-each=5`、手動のシナリオ1〜5を確認し、`APP_BASE_URL` を LAN のアドレスにしてタブレットとスマホから QR で入口を開けることも確認する。SC-001 と SC-002 は自動試験では測れないので、初めて使う人に操作してもらい、時間を測る

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (Phase 1)**: 依存なし
- **Foundational (Phase 2)**: Setup の完了後。すべてのストーリーをブロックする
- **User Stories (Phase 3〜7)**: Foundational の完了後
- **Polish (Phase 8)**: 対象のストーリーがすべて完了した後

### User Story Dependencies

```text
Phase 1 → Phase 2 → US1 → US2 ─┬→ US3 ─────────┐
                                └→ US4 → US5 ───┴→ Phase 8
```

- **US1 (P1)**: Foundational のみに依存する
- **US2 (P1)**: US1 に依存する。入口を持つグループと、コードを確認する手段が必要である
- **US3 (P2)**: US1 に依存する。試験のデータとして US2 の利用者登録も使う
- **US4 (P3)**: US1 と、US2 のコードの照合(T046)に依存する
- **US5 (P3)**: US2 と US4 に依存する。申請の作成は US2 の入力処理に含まれる。US5 は、US4 で作る `routers/requests.py`、`requests/page.tsx`、通知の API と試験に、同名の申請の処理と画面を追加する

### Within Each User Story

- 試験を先に書き、失敗することを確かめる
- schemas → services → routers → 画面 の順に進める
- ストーリーを完了してから次へ進む

### 順序に注意する箇所

- `backend/tests/test_permissions.py` は未登録の API があると失敗する。**ルーターを追加するストーリーで、必ず表の行も追加する**
- `backend/app/services/entries.py`、`backend/app/routers/entries.py`、`backend/app/services/requests.py` は複数のストーリーで編集するので、ストーリーをまたいで並列に作業しない
- US2 の時点では `/pending` がないので、確認待ちの端末は US5 が完了するまで 404 になる

### Parallel Opportunities

- 各フェーズの [P] のタスクは同時に進められる
- US2 の完了後、US3 は US4 → US5 の流れと並列に進められる
- US5 は US4 のファイルに追加するので、US4 より先には進められない

---

## Parallel Example: User Story 1

```bash
# 試験をまとめて作成する:
Task: "backend/tests/test_auth.py を作成する"
Task: "backend/tests/test_groups.py を作成する"
Task: "backend/tests/test_permissions.py の表に行を追加する"
Task: "frontend/e2e/admin-auth.spec.ts を作成する"

# 認証の画面の完了後、残りの画面をまとめて作成する:
Task: "frontend/src/app/admin/page.tsx を作成する"
Task: "frontend/src/app/admin/groups/new/page.tsx を作成する"
Task: "frontend/src/app/admin/groups/[id]/page.tsx を作成する"
Task: "frontend/src/app/admin/groups/[id]/invites/page.tsx を作成する"
```

## Parallel Example: User Story 2

```bash
# 試験をまとめて作成する:
Task: "backend/tests/test_residents.py を作成する"
Task: "backend/tests/test_entries.py を作成する"
Task: "backend/tests/test_concurrency.py を作成する"
Task: "frontend/e2e/resident-start.spec.ts を作成する"
Task: "frontend/e2e/resident-a11y.spec.ts を作成する"
```

## Parallel Example: User Story 4

```bash
# 画面をまとめて作成する:
Task: "frontend/src/components/EntryQrCode.tsx を作成する"
Task: "frontend/src/app/admin/e/[token]/page.tsx を作成する"
Task: "frontend/src/app/admin/groups/[id]/requests/page.tsx を作成する"
Task: "frontend/src/app/admin/groups/[id]/members/page.tsx を作成する"
```

---

## Implementation Strategy

### MVP First (US1 + US2)

spec では US1 と US2 がともに P1 である。US1 だけでは利用者の体験を見せられないので、この2つを MVP とする。

1. Phase 1: Setup を完了する
2. Phase 2: Foundational を完了する
3. Phase 3: US1 を完了して、単独で確認する
4. Phase 4: US2 を完了して、単独で確認する
5. **STOP and VALIDATE**: 管理者がグループを作り、利用者が入口から始めて、開き直しても使えることを確認する

### Incremental Delivery

1. Setup + Foundational → 土台の完成
2. US1 + US2 → MVP
3. US3 → 利用者一覧での見守り
4. US4 → 展示デモが完成(コード入りの入口、SC-008)。複数の管理者での見守り
5. US5 → 同名の確認
6. Polish → 全体の確認

### 期限が迫ったときの判断

展示デモで動くことを最優先する(憲法)。来場者がコード入りの QR から始めるので、展示デモは US4 までで完成する。時間が足りなければ US5 を後へ回せる。ただし US5 がないと同名の申請を処理できず、同じ名前を入れた来場者は確認待ちのまま進めなくなる。その場合は POP で重ならないニックネームを強く案内する。

---

## Notes

- [P] は別のファイルで、依存がないタスク
- [Story] はタスクとユーザーストーリーの対応を示す
- 実装の前に試験が失敗することを確かめる
- 各 Checkpoint で止めて、そのストーリーを確認できる
- 避けること: あいまいなタスク、同じファイルでの競合、ストーリーの独立性を壊す依存

---

## Phase 9: Convergence

- [X] T103 別のタブでのログアウトとアカウントの切り替えを、元のタブへ非同期で知らせる。`frontend/src/components/AccountWatcher.tsx` を作成して `AdminHeader` に組み込み、表示中の管理者の `id` を受け取る。`BroadcastChannel("kikumimi-admin")` を使い、`AuthForm` はログインと登録の成功時に、`LogoutButton` はログアウト時に送信する。あわせて `visibilitychange` と `focus` で `GET /api/auth/me` を確かめ直す(BroadcastChannel が届かない場合や、期限切れに備えるため)。ログアウトや期限切れを検知したら、表示済みのデータを残さないよう、直ちに `/admin/login?next=<元のパス>&reason=logged_out` へ移動する。別のアカウントを検知したら、切り替わったこととその新しいメールアドレスを通知に表示して、`/admin` へ移動する(前のアカウントのグループは 404 になりうるため)。`frontend/e2e/admin-auth.spec.ts` に、同じブラウザコンテキストの2つのタブで、ログアウトしたときと別のアカウントでログインしたときに、元のタブが操作なしで切り替わる試験を追加する per FR-032、エッジケース「ログインの有効期限が切れた状態で操作」(missing)
- [X] T104 ログイン画面へ移動した理由を、`frontend/src/app/admin/login/page.tsx` に表示する。`frontend/src/lib/api.ts` の 401 による移動と、`frontend/src/lib/auth.ts` の `loginPath` に `reason` を加える(`session_expired`、T103 の `logged_out`)。文言は `frontend/src/lib/messages.ts` に置き、「ログインの有効期限が切れたか、別の画面でログアウトされました。もう一度ログインしてください」のように理由と次の行動を伝える。値の決まった `reason` だけを受け付け、それ以外は無視する(任意の文字列を画面に出さないため)。`frontend/e2e/admin-auth.spec.ts` の、Cookie を消して操作する試験で、文言が表示されることも確認する per エッジケース「ログインの有効期限が切れた状態で操作」(partial)
- [X] T105 メンバーも、グループの管理者の一覧を見られるようにする。オーナー権限の付与と取り消しは、引き続きオーナーに限る。`backend/app/routers/groups.py` の `GET /api/groups/{id}/members` を `CurrentMembership` にし、`backend/tests/test_permissions.py` の行を `members(200)` に変える。`frontend/src/components/GroupNav.tsx` のメンバーのリンクを全員に出し、`frontend/src/app/admin/groups/[id]/members/page.tsx` ではオーナーにだけ `RoleButton` を表示する。自分の権限を取り消した直後の画面も、一覧を残して操作だけを消す形にする。`specs/001-admin-auth/contracts/api.md` と `contracts/screens.md` の権限の欄を更新し、`frontend/e2e/invites.spec.ts` で、メンバーには一覧が見えて付与と取り消しのボタンがないことを確認する per FR-041(contradicts)
- [X] T106 `frontend/src/lib/messages.ts` の `last_owner` の文言を「グループには1名以上のオーナーが必要です」にし、`frontend/e2e/invites.spec.ts` の、最後のオーナーを拒否する試験の期待値を合わせる per FR-037、US4/AC16(partial)
- [X] T107 `/admin/login` と `/admin/register` の見出し、フォーム、リンクを左右中央にそろえる。`frontend/src/app/globals.css` にログインと登録の画面のためのクラス(例: `.admin-auth`)を追加して、両方の画面に付ける。他の管理画面の `.admin-form` の配置は変えない per US1(partial)
- [X] T108 `frontend/src/app/globals.css` の `html` に `scrollbar-gutter: stable` を指定し、スクロールバーの有無でページが横に揺れないようにする。`overflow-x: hidden` と組み合わせても、タブレットの画面幅で横にはみ出さないことを `frontend/e2e/resident-a11y.spec.ts` で確かめる per FR-022(partial)
- [X] T109 `frontend/src/app/globals.css` の `.admin-code` を `font-weight: bold` にし、`letter-spacing` と `font-family` の指定を外す。`.admin-url` は `font-family` の指定を外して、青い文字にする(例: `--link: #1a56c4` を `:root` に追加して使う)。`/admin/groups/[id]/invites` で使っている per US4/AC17(partial)
- [X] T110 `frontend/src/app/admin/e/[token]/page.tsx` で、`AdminHeader` 以外の要素(見出し、案内、`JoinForm`)を `main` で囲み、左右中央にそろえる。`AdminHeader` は `main` の外に出し、外側の要素(例: `<div className="admin">`)に置く。`JoinForm` の結果の表示も同じ配置にする per US4/AC2(partial)
- [X] T111 [US1] 管理者の名前を backend に追加する。`backend/app/models.py` の `Admin` に `name`(`VARCHAR(20)`、NOT NULL、UNIQUE なし)を加え、`backend/alembic/versions/0001_initial.py` の `admins` にも同じ列を加える。本機能は main に未マージで、残すべき既存のデータがないので、マイグレーションを分けず、既存の行も埋めない。手元の DB は `docker compose down -v` で作り直す(`test_schema.py` でモデルとマイグレーションの一致を確かめる)。`backend/app/schemas.py` の `RegisterRequest` に `name` を加え、NFC に正規化して前後の空白(全角を含む)を除き、1〜20文字を検証する(利用者の名前と同じ処理を使う)。`backend/app/routers/auth.py` の register で保存し、register、login、me の応答と `GET /api/groups/{id}/members`、`GET /api/groups/{id}/join-requests` の応答に `name` を含める。`backend/tests/test_auth.py` に、名前の正規化と長さ、同じ名前でも別のメールアドレスなら登録できることの試験を追加し、`test_groups.py` と `test_join_requests.py` で応答に `name` があることを確認する per FR-001、FR-043(missing)
- [X] T112 [US1] `frontend/src/components/AuthForm.tsx` の登録の画面に「名前(ニックネーム)」の入力欄を、メールアドレスより前に追加する。欄の下に「名前は、同じグループの他の管理者に表示されます。見分けやすいよう、同じグループに同じ名前の人がいないか確かめてください」という注意書きを置く。`frontend/src/lib/types.ts` の `Me`、`Member`、`JoinRequestForOwner` に `name` を加え、`AdminHeader` では名前を、メンバーの画面と参加申請の一覧では名前とメールアドレスを並べて表示する(名前が重なっても見分けられるよう、メールアドレスは残す)。`frontend/e2e/helpers.ts` の登録の補助関数と、登録の画面を操作する試験(`admin-auth.spec.ts`、`demo.spec.ts`、`before-hydration.spec.ts`)を名前の入力に合わせ、注意書きが表示されることも確認する per FR-043(missing)

---

## Phase 10: Convergence

- [X] T113 1つのブラウザで管理者と利用者を同時に使わせない。先に使っている方を優先する(R19)。backend: `backend/app/routers/auth.py` の register と login で、認証情報を確かめる前に、Cookie の端末が登録済みまたは確認待ちなら 409 `device_in_use` を返す。`backend/app/services/entries.py` の利用者の入力では、コードを照合する前に、有効な管理者のログインがあれば 409 `admin_logged_in` を返す(入力ミスに数えない)。エラーコードは `backend/app/errors.py` に加える。`backend/tests/test_permissions.py` の resident、register、login の行を新しい期待値にし、`test_auth.py` と `test_residents.py` に、拒否されることと、切り替えや取り下げ、ログアウトの後は使えることの試験を追加する。frontend: `/admin/login` と `/admin/register` は、利用中の端末では入力欄の代わりに、利用者の画面で「利用者を切り替える」か「ちがう名前で入れなおす」を押してからログインするよう案内する。`/e/[token]` は、ログイン中なら入力欄の代わりに、ログアウトしてから始めるよう案内する。`frontend/src/lib/messages.ts` に文言を加え、`frontend/e2e/isolation.spec.ts` の、利用者として登録済みのブラウザで管理者としてログインする試験を、拒否されることの試験に改める。同じコンテキストで管理者と利用者を使っている試験は、別のコンテキストに分ける per FR-044、US2/AC4(contradicts)
- [X] T114 管理者用の入口を開いた時点で、参加済みや申請中であることを表示する。`backend/app/routers/entries.py` に `GET /api/entries/{token}/join` を追加し、所属していれば `{status:"already_member", group_name, group_id}`、未処理の申請があれば `{status:"pending", group_name}`、どちらでもなければ `{status:"none"}` を返す(グループ名を返さない)。利用者用の入口と存在しない入口は 404 にする。`backend/tests/test_join_requests.py` と `test_permissions.py` に試験と行を加える。`frontend/src/app/admin/e/[token]/page.tsx` はこの状態を取得し、参加済みならグループへのリンクを、申請中なら申請中であることを、入力欄の代わりに表示する。`frontend/e2e/invites.spec.ts` の、参加済みの管理者の試験を、入口を開いた時点で表示される形に改め、申請中の場合も確かめる per FR-045、US4/AC6(partial)
- [X] T115 `frontend/src/app/admin/groups/[id]/requests/page.tsx` で、同名の申請の説明文(承認と却下の意味)を、未処理の申請があるときだけ表示する。申請がないときは「未処理の申請はありません。」だけにする。`frontend/e2e/invites.spec.ts` などで、申請がないときに説明文が出ないことを確かめる per US5/AC2(partial)
- [X] T116 `frontend/src/components/GroupSwitcher.tsx` を、横に並べるリンクから、プルダウン(`<select>`)で選んで移動する形にする。ラベルは「グループ」とし、今のグループを選択済みにする。画面の準備ができる前は操作できないようにする(`useHydrated`)。選ぶと移動することを `frontend/e2e/isolation.spec.ts` などで確かめる per FR-008、US3/AC2(partial)(T121 でモーダルに置き換えた)
- [X] T117 `frontend/src/app/admin/groups/new/page.tsx` を、`/admin/e/[token]` と同じく、`AdminHeader` を `main` の外に出し、本文を `main.admin-centered` で囲んで左右中央にそろえる。`frontend/e2e/admin-auth.spec.ts` の中央の試験に `/admin/groups/new` を加える per US1/AC6(partial)

---

## Phase 11: Convergence

- [X] T118 有効期限を過ぎた管理者用招待コードを表示しない。`backend/app/services/entries.py` の `admin_entry_view` で、期限切れのときは `code` と `expires_at` を `null`、`status` を `not_issued` にして返す(照合での期限切れの扱いは変えない)。`backend/tests/test_entries.py` の30分の期限の試験を、期限後は発行前と同じ表示になる形に改める。`frontend/src/app/admin/groups/[id]/invites/page.tsx` から `expired` の表示を外す per FR-048、US4/AC24(missing)
- [X] T119 管理者の除外と脱退を追加する。`backend/app/services/memberships.py` に、`change_role` と同じくグループの行をロックしてオーナーの人数を数える `remove_member` を実装し、最後の1名のオーナーなら 409 `last_owner` を返す。`backend/app/routers/groups.py` に `DELETE /api/groups/{id}/members/{adminId}`(オーナー)と `POST /api/groups/{id}/leave`(所属)を追加する。`backend/tests/test_memberships.py`、`test_concurrency.py`、`test_permissions.py` に試験と行を加える(外した後に 404 になること、再び申請できること、同時の除外と取り消しでもオーナーが残ること)。`frontend/src/app/admin/groups/[id]/members/page.tsx` に、オーナーには他の管理者の「グループから外す」を、全員には自分の行の「グループを抜ける」を、確認のダイアログ付きで置き、抜けたら `/admin` へ移る。`frontend/e2e/invites.spec.ts` で確かめる per FR-046、US4/AC21〜23(missing)
- [X] T120 利用者の登録解除を追加する。`backend/app/services/requests.py` に、利用者の行をロックしてから、その利用者への同名の申請を削除し、結びついた端末の `resident_id` を NULL にして、利用者を削除する処理を実装する。`backend/app/routers/groups.py` に `DELETE /api/groups/{id}/residents/{residentId}`(所属)を追加し、他のグループの ID は 404 にする。`backend/tests/test_residents.py`(または新しい `test_resident_removal.py`)、`test_permissions.py` に、端末が `none` ではなく入力画面に戻る状態になること、確認待ちの端末も入力画面に戻ること、同じ名前で新しく登録できることの試験を加える。`frontend/src/app/admin/groups/[id]/page.tsx` の利用者一覧に、確認のダイアログ付きの「登録を解除」を置く。`frontend/e2e/isolation.spec.ts` などで、解除すると一覧から消え、端末が入力画面に戻ることを確かめる per FR-047、US3/AC5(missing)

---

## Phase 12: Convergence

- [X] T121 [US3] `frontend/src/components/GroupSwitcher.tsx` を、T116 のプルダウンから、ボタンで開くモーダル(ネイティブの `<dialog>` と `showModal()`)の一覧から選ぶ形に改める。プルダウンでは長いグループ名が切れ、タッチ操作で選び間違えやすいためである。ボタンの横に今のグループ名を出し、一覧では今のグループに `aria-current="page"` と「(表示中)」を付ける。Esc、背景の押下、「閉じる」で閉じる。移動先は今と同じ画面(`/invites`、`/requests`、`/members` など)にする。`/admin/groups/[id]` に加えて、`invites`、`requests`、`members` の画面にも置く。所属が1つだけなら出さない。`frontend/e2e/isolation.spec.ts` で、モーダルから選んで移ること、3つの画面で同じ画面のまま移ること、Esc で閉じることを確かめる per FR-008、US3/AC2
- [X] T122 [US4] `frontend/src/components/CopyButton.tsx` を作成し、`frontend/src/app/admin/groups/[id]/invites/page.tsx` の入口のリンク(利用者用、展示用(コード入り)、管理者用)とコード(利用者用、管理者用)の横に置く。手で選ぶと長いリンクの端が欠けたり、余分な空白が入ったりしやすいためである。Clipboard API は HTTPS か localhost でしか使えないので、展示会の LAN の HTTP では `textarea` と `execCommand("copy")` で代わりにコピーする。結果は `role="status"` で知らせる。コードがないときはボタンを出さない。`frontend/e2e/invites.spec.ts` で、5つのボタンでクリップボードに正しい値が入ることと、未発行のコードにボタンがないことを確かめる per US4/AC17、FR-039

---

## Phase 13: Convergence

- [X] T123 外された、または抜けた管理者が開いたままのグループの画面で操作したとき、グループが見つからない表示にする。今は `EntryCodeActions`、`RemoveResidentButton`、`RemoveMemberButton`、`RoleButton`、`RequestActions` が 404 `not_found` を受け取ると、ボタンの横に「見つかりませんでした」と出すだけで、グループの画面が残る。404 を受け取ったら `router.refresh()` で画面を取得し直し、所属がなければ SSR の `notFound()` で 404 の画面にする(所属が残っていて、対象の利用者や申請だけがない場合は、取得し直した一覧がそのまま正しい表示になる)。`frontend/e2e/invites.spec.ts` の、メンバーを外す試験に、外されたメンバーが開いていた招待コードの画面でコードを再発行しようとすると 404 の画面になることを加える per エッジケース「外された、または抜けた管理者がグループの画面を開いていた場合」(partial)
- [X] T124 `scripts/exhibit-hotspot.ps1` を設計の文書に位置づける。spec、plan、tasks のどこにもないまま追加されている。`specs/001-admin-auth/plan.md` の Project Structure に `scripts/`(展示と実機の確認で使う、ノートPCのモバイルホットスポットの操作)を加え、Technical Context の Constraints の「展示会の LAN 内の HTTP でも動く」に、会場の LAN としてノートPCのホットスポットを使うことを書く(docker compose の外で動くのは、Windows のホットスポットをコンテナから操作できないためと、憲法の技術スタックに合わせて理由を残す)。`specs/001-admin-auth/quickstart.md` の「前提」に、Wi-Fi の QR を作るためにホストの Node.js 22 と `frontend/` での `npm ci` が要ることを加える per plan: Constraints、Constitution 技術スタック(unrequested)

---

## Phase 14: Convergence

- [X] T125 backend の試験を、コンテナの環境変数(`.env`)に左右されないようにする。今は `backend/tests/conftest.py` が `get_settings()` の値を環境変数から読んだまま使うので、quickstart の展示の手順で `.env` に `DEVICE_TTL_MINUTES=30` を設定すると、端末の有効期間がないことを前提にした `test_residents.py` の4件(`TestRegister` の2件、`TestTouch`、`TestNoDeviceTtl`)が失敗する。`conftest.py` に autouse の fixture を加え、各試験の前に `device_ttl_minutes` を `None`、`cookie_secure` を `False`、`app_base_url` を固定の値にして、試験の後で元に戻す(期間や URL を確かめる試験は、これまでどおり `settings` fixture で書き換える)。`DEVICE_TTL_MINUTES=30` と `APP_BASE_URL=http://192.168.137.1:3000` で起動したコンテナで `docker compose exec backend uv run pytest` がすべて成功することを確かめる per plan: テスト方針「試験の間で状態を共有しない」、quickstart「自動試験」(partial)
