---

description: "体調記録・要望フォームの実装タスク"
---

# Tasks: 体調記録・要望フォーム

**Input**: `specs/005-health-requests/` の設計ドキュメント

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
- **権限の判定**: `backend/app/deps.py` に集約し、画面の分岐に頼らない(FR-025)。管理画面の API は 001 の `CurrentMembership` を使い、記録と要望は必ずパスのグループの中で探す。他のグループの ID は存在しない ID と同じ 404 `not_found` にする(FR-024)。
- **時刻**: `backend/app/clock.py` の `utcnow()` から取得し、`datetime.now()` を直接呼ばない。「今日」は `backend/app/jst.py` で求める(research R6)。
- **文字数**: 質問、答え、自由記入、短い文は、NFC にそろえ、前後の空白(全角を含む)を除いて、文字(コードポイント)で数える。backend は 001 の `_short_name` と同じ書き方、frontend は `frontend/src/lib/text.ts` を使う(research R9)。
- **名前**: 要望は `wish`/`wishes` と呼ぶ。001 の `requests`(申請)と混ぜない(research R1)。
- **新しい API を足したら**: 同じタスクの中で `backend/tests/test_permissions.py` の表に行を足す。表にない API があると試験が失敗する。

---

## Phase 1: Setup (Shared Infrastructure)

**Purpose**: 001 の土台をそのまま使う。新しいパッケージやサービスは足さない(plan.md)

- [X] T001 001 の自動試験が今のブランチで通ることを確かめる(`docker compose exec backend uv run pytest`、`uv run ruff check .`、`docker compose exec frontend npm run lint`、`npx tsc --noEmit`)。失敗があれば、005 の作業を始める前に原因を報告する

**Checkpoint**: 001 の試験がすべて通る

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: すべてのユーザーストーリーが使うテーブル、権限の部品、既定の質問、試験の補助を作る

**⚠️ CRITICAL**: このフェーズが終わるまで、ユーザーストーリーの作業は始められない

- [X] T002 [P] `backend/app/errors.py` に 005 のエラーコードを足す: `QUESTIONS_CHANGED = "questions_changed"`、`ALREADY_DONE = "already_done"`、`ALREADY_OPEN = "already_open"`、`ALREADY_CONFIRMED = "already_confirmed"`、`ALREADY_UNCONFIRMED = "already_unconfirmed"`。冒頭のコメントに、005 のコードは `specs/005-health-requests/contracts/api.md` と一致させることを足す。`backend/tests/test_permissions.py` の `ERROR_STATUS` にも、表で使うものを足す
- [X] T003 `backend/app/models.py` に data-model.md の3つのテーブルを足す。`HealthQuestionSet`(`health_question_sets`): `id` CHAR(36) PK、`group_id` FK → care_groups、`version` INT で `(group_id, version)` の UNIQUE、`questions` JSON、`created_at`、`created_by` CHAR(36) NULL の FK → admins(既定の質問は NULL)。`HealthCheck`(`health_checks`): `id`、`group_id` FK → care_groups、`resident_id` FK → residents、`submission_id` CHAR(36) で `(resident_id, submission_id)` の UNIQUE、`question_set_id` FK → health_question_sets、`answers` JSON、`has_negative` BOOLEAN、`note` VARCHAR(200) NULL、`created_at`、`confirmed_by` CHAR(36) NULL の FK → admins、`confirmed_at` DATETIME NULL。索引は `(group_id, created_at)`、`(group_id, confirmed_at)`、`(resident_id, created_at)`。`Wish`(`wishes`): `id`、`group_id`、`resident_id`、`submission_id` で `(resident_id, submission_id)` の UNIQUE、`category` ENUM('talk','drink','room_temp','health','other')、`note` VARCHAR(100) NULL、`status` ENUM('open','done')、`created_at`、`done_by` CHAR(36) NULL の FK → admins、`done_at` DATETIME NULL。索引は `(group_id, status, created_at)`、`(resident_id, created_at)`。`WishCategory`、`WishStatus` の `Literal` も定義する
- [X] T004 `backend/alembic/versions/0002_health_and_wishes.py` を作成する(`down_revision = "0001"`)。T003 の3テーブルを作り、既存のすべての `care_groups` に既定の質問の版1(`version=1`、`created_by=NULL`)を挿入する。既定の質問は T007 の定数と同じ内容をマイグレーションの中に書く(後で定数が変わっても、適用済みのマイグレーションの結果が変わらないようにするため、import しない)。`downgrade` は3テーブルを削除する。`backend/tests/test_schema.py` のモデルとマイグレーションの一致の試験が通ることを確かめる
- [X] T005 [P] `backend/app/jst.py` を作成する。`today_start_utc() -> datetime` は、`clock.utcnow()` を日本時間(UTC+9 固定)に直した日の0時を、タイムゾーンなしの UTC で返す。`zoneinfo` を使わない理由(slim のイメージに tzdata がないことがある。日本には夏時間がない)をコメントに書く(research R6)
- [X] T006 [P] `backend/app/deps.py` に `current_resident(device: CurrentDevice) -> Resident` と `CurrentResident` を足す。端末が利用者に結びついていなければ 401 `device_not_found` を返す。有効期間切れは `current_device` がすでに 401 にする。登録を解除された利用者の端末も同じ 401 になり、画面が 001 の入口の案内へ移ることを docstring に書く(contracts/api.md の権限「利用者」)
- [X] T007 `backend/app/services/health_questions.py` を作成する。既定の3問の定数 `DEFAULT_QUESTIONS`(「体の調子」げんき/ふつう/つらい、「よく眠れましたか」よく眠れた/ふつう/眠れなかった、「食欲はありますか」ある/ふつう/ない。マイナスの答えは「つらい」「眠れなかった」「ない」。FR-002、FR-006)、`create_default_set(db, group_id)`(版1を追加する。commit しない)、`current_set(db, group_id) -> HealthQuestionSet`(`version` が最大の行)を実装する。`backend/app/services/memberships.py` の `create_group` で、入口と同じトランザクションの中で `create_default_set` を呼ぶ
- [X] T008 `backend/tests/conftest.py` の `Factory.group` でも既定の質問の版1を作る(`Factory` は `create_group` を通らないため)。あわせて、利用者の記録と要望を直接作る `Factory.health_check(resident, *, answers=None, note=None, has_negative=False, created_at=None, confirmed_by=None)` と `Factory.wish(resident, *, category="drink", note=None, status="open", created_at=None)` を足す
- [X] T009 `backend/app/services/requests.py` の `remove_resident` で、利用者の行を消す前に、その利用者の `health_checks` と `wishes` を削除する(FR-022)。`backend/tests/test_resident_removal.py` に、記録と要望のある利用者を解除すると、両方が消えることの試験を足す
- [X] T010 [P] `frontend/src/lib/types.ts` に 005 の型を足す: `DeviceHome`、`DeviceHealthQuestions`、`HealthCheckCreated`、`HealthCheckItem`、`HealthCheckFilter`(`"all" | "unconfirmed" | "negative" | "negative_unconfirmed" | "negative_confirmed"`)、`WishCategory`、`WishStatus`、`WishItem`、`HealthQuestionSet`、`Page<T>`(`{ items: T[]; has_more: boolean }`)。形は contracts/api.md のとおり
- [X] T011 [P] `frontend/src/lib/text.ts` に `textLength(value: string): number` を足す(`nameLength` と同じ数え方。自由記入、短い文、質問、答えで使う)。`nameLength` は `textLength` を呼ぶ形にして、数え方を1か所にまとめる
- [X] T012 [P] `frontend/src/components/CountedTextarea.tsx` を作成する。大きな文字(24px以上)の `textarea` で、`textLength` が上限を超える入力を受け付けず、「あと N 文字」を表示する。上限は props で受け取る(自由記入200、短い文100。research R9)。`maxLength` 属性に頼らない理由(UTF-16 で数えるため)をコメントに書く
- [X] T013 [P] `frontend/src/lib/messages.ts` に 005 の文言を足す。要望の項目の言葉(`talk` 話を聞いてほしい、`drink` 飲み物がほしい、`room_temp` 部屋が暑い・寒い、`health` 体のことで相談したい、`other` そのほか)、要望の状態の言葉(`open` 職員さんに届いています、`done` 職員さんが対応しました)、contracts/screens.md の「主な文言の方針」、管理画面の 409 の文言(「ほかの管理者がすでに操作しました」、`questions_changed` は「ほかの管理者が質問を変更しました。開き直してから、もう一度変更してください」)
- [X] T014 [P] `frontend/e2e/helpers.ts` に、利用者の端末を登録済みにしたブラウザのコンテキストを作る補助関数を足す(既存の利用開始の補助があれば使う)

**Checkpoint**: マイグレーション `0002` が適用され、001 の試験がすべて通る。新しいグループと既存のグループの両方に既定の質問がある

---

## Phase 3: User Story 1 - 利用者が今日の体調を記録する (Priority: P1) 🎯 MVP

**Goal**: 利用者が `/home` から「きょうの体調」を選び、グループの質問にボタンで答え、任意の自由記入を添えて送れる。記録はすべて未確認で保存され、管理画面の通知に数が出る

**Independent Test**: 登録済みの端末で体調を記録し、管理画面の通知に未確認の記録の数(マイナスの答えがあればその数も)が出ることと、API で取得した記録に同じ答えと日時があることを確かめる

### Tests for User Story 1 ⚠️

> **NOTE: Write these tests FIRST, ensure they FAIL before implementation**

- [X] T015 [P] [US1] `backend/tests/test_health_checks.py` を作成し、記録の受け付けの試験を書く: `GET /api/device/health-questions` が今の版の質問を返し、どの答えがマイナスかを含まないこと(research R3)。`POST /api/device/health-checks` が201で保存し、質問と答えの言葉とマイナスかどうかを版から写すこと(FR-031)。`has_negative` と応答の値。マイナスの答えがなくても未確認で保存されること(FR-006)。答えの数の過不足、範囲外の番号、他のグループの版の ID は 422 `validation_error`。今の版でない自分のグループの版でも保存できること(答えている途中の変更)。自由記入の正規化(前後の空白、NFC)、空白だけは NULL、200文字は通り201文字は 422(FR-033)。同じ日に2回送ると2件になること(FR-005)。`GET /api/device/home` の `checked_today` が日本時間の0時の直前の記録では翌日に false、直後の記録では true になること(`frozen_clock` を使う。research R6)
- [X] T016 [P] [US1] `backend/tests/test_device_access.py` を作成する。有効期間を過ぎた端末、登録を解除された利用者の端末、Cookie のない端末から `POST /api/device/health-checks` を送ると 401 `device_not_found` で、記録が保存されないこと(FR-023、spec の Edge Cases)。US2 の後で要望の送信も同じ試験に足す
- [X] T017 [P] [US1] `backend/tests/test_concurrency.py` に、同じ `submission_id` の記録を2つのスレッドから同時に送ると1件だけ保存され、両方の応答が同じ `id` になる試験を足す。`backend/tests/test_health_checks.py` に、順に2回送った場合は2回目が200で同じ `id` を返し、本文が違っても最初の内容のままであることも足す(FR-019、SC-005、research R4)
- [X] T018 [P] [US1] `backend/tests/test_notifications.py` に、`unconfirmed_health_checks` と `unconfirmed_negative_health_checks` の数え方(他のグループの記録を数えない、確認済みは数えない、オーナーとメンバーで同じ値)の試験を足す(FR-015)
- [X] T019 [P] [US1] `frontend/e2e/health-check.spec.ts` を作成する: `/home` の「きょうの体調」から1画面に1問ずつ出ること、答えを選ぶと次へ進むこと、「もどる」で前の答えが選ばれた状態で戻ること、「やめる」で何も保存されないこと、全問の後に自由記入の欄と「これでおくる」が出ること、自由記入なし・ありの送信でお礼が出て `/home` に戻り「きょうの体調は、おくってあります」が出ること、マイナスの答えで「職員さんにお知らせしました」が出ること、送信中は「これでおくる」が押せないこと、API への通信を一度止めると答えと文が残ったまま再送の案内が出て、再送で1件だけ保存されること(FR-018)、「きょうの体調」から送るまでの操作が既定の3問で5回以内であること(SC-001)

### Implementation for User Story 1

- [X] T020 [US1] `backend/app/schemas.py` に US1 の入出力を足す: `DeviceHealthQuestionsOut`(`question_set_id`、`questions: [{text, choices: [str]}]`)、`HealthCheckCreate`(`submission_id` は UUID、`question_set_id`、`answers: list[int]`、`note` は省略・`null`・空文字を「書かなかった」とし、NFC と前後の空白の除去の後に1〜200文字、空白だけなら None)、`HealthCheckCreatedOut`(`id`、`has_negative`)、`DeviceHomeOut`(`checked_today`、`wishes: list` は US2 まで空)。`NotificationsOut` に `unconfirmed_health_checks: int` と `unconfirmed_negative_health_checks: int` を足す
- [X] T021 [US1] `backend/app/services/health_checks.py` を作成する。`create_health_check(db, resident, body)` は data-model.md の「体調の記録を受け付ける」の順に処理する(同じ `submission_id` があれば保存せず返す、版が利用者のグループのものか確かめる、答えの数と番号を確かめる、版から写して `has_negative` を求め、未確認で保存する、UNIQUE の違反は先の記録を返す)。戻り値で新規か再送かを区別し、ルーターが 201 と 200 を出し分けられるようにする。`checked_today(db, resident_id) -> bool` は `jst.today_start_utc()` 以降の記録があるかを返す
- [X] T022 [US1] `backend/app/routers/device_forms.py` を作成し、`GET /api/device/home`、`GET /api/device/health-questions`、`POST /api/device/health-checks` を `CurrentResident` で実装する。`backend/app/main.py` にルーターを登録する。`backend/tests/test_permissions.py` に3行を `device_only(...)` で足す(POST の本文は今の版の ID と既定の3問の答えを `World.values` から作る)
- [X] T023 [US1] `backend/app/services/requests.py` の `notifications` で、グループの `confirmed_at IS NULL` の記録の数と、そのうち `has_negative` のものの数を返す(research R7)
- [X] T024 [US1] `frontend/src/components/HealthCheckForm.tsx` を作成する(client component)。contracts/screens.md の「体調の記録の流れ」のとおり、質問を1つずつ表示し、答えを選ぶと次の質問へ進む。2問目から「もどる」(前の答えを選んだ状態で表示)、どの段階にも小さな「やめる」。全問の後に `CountedTextarea`(上限200)と「これでおくる」。`submission_id` は `crypto.randomUUID()` で画面を開いたときに1回作り、再送でも同じ値を使う。送信中はボタンを無効にする。失敗したら答えと文を残し、「うまくおくれませんでした。もう一度おしてみてください」を出す。401 `device_not_found` では 001 の振り分け(`deviceDestination`)に従って移動する。成功したらお礼(`has_negative` なら「職員さんにお知らせしました。急ぐときは、職員さんを呼んでください」も)を出し、数秒後または「もどる」で `/home` に移る
- [X] T025 [US1] `frontend/src/app/(resident)/health/page.tsx` を作成する。`/home` と同じく端末の状態を確かめ、登録済みでなければ振り分ける。`GET /api/device/health-questions` を SSR で取得して `HealthCheckForm` に渡す。途中で質問が変わっても、送るまでこの質問を使う(spec の Edge Cases)
- [X] T026 [US1] `frontend/src/app/(resident)/home/page.tsx` に、「きょうの体調」の大きなボタン(`/health` へ)、`GET /api/device/home` の `checked_today` による「きょうの体調は、おくってあります」、「急ぐときは職員さんを呼んでください」を足す。001 のあいさつと「利用者を切り替える」は残す(research R10)
- [X] T027 [US1] `frontend/src/components/NotificationBanner.tsx` に、「未確認の体調の記録が N 件あります(うちマイナスの答えを含むもの M 件)」を足す。M が1以上なら、ほかの通知より目立つ表示にする。記録の画面へのリンクは US4 で足す
- [X] T028 [US1] `frontend/e2e/resident-a11y.spec.ts` に、`/home` と `/health` の各段階の文字とボタンの実寸(本文24px以上、ボタン64px以上)とスマホの画面幅の確認を足す(FR-017)

**Checkpoint**: 利用者が体調を記録でき、管理画面の通知に数が出る。US1 の試験がすべて通る

---

## Phase 4: User Story 2 - 利用者が職員に要望を伝える (Priority: P1)

**Goal**: 利用者が `/home` の「おねがい」から項目を選び、任意の短い文を添えて要望を送れる。`/home` に24時間以内の要望と状態が出て、管理者は通知と未対応の要望の一覧で内容を見られる

**Independent Test**: 利用者の端末で要望を送り、管理画面の通知と要望の画面に利用者の名前、項目、文、送った日時が出ること、利用者の `/home` に「職員さんに届いています」が出ることを確かめる

### Tests for User Story 2 ⚠️

- [ ] T029 [P] [US2] `backend/tests/test_wishes.py` を作成する: `POST /api/device/wishes` が201で未対応として保存すること、項目が5つ以外なら 422、短い文の正規化と100文字の上限(101文字は 422)と空白だけは NULL(FR-026)、「そのほか」でも文なしで送れること、同じ項目を続けて送るとそれぞれ保存されること(spec の Edge Cases)、同じ `submission_id` の再送は200で同じ `id`(FR-019)、`GET /api/device/home` の `wishes` が24時間以内の自分の要望だけを新しい順に返し、24時間を1秒過ぎたものを含まないこと(FR-027。`frozen_clock`)、`GET /api/groups/{id}/wishes?status=open` が古い順に利用者の名前、項目、文、送った日時を返すこと(FR-012)、他のグループの要望を含まないこと(FR-024)
- [ ] T030 [P] [US2] `backend/tests/test_notifications.py` に `open_wishes` の数え方の試験を足す。`backend/tests/test_device_access.py` に要望の送信の 401 の試験を足す
- [ ] T031 [P] [US2] `frontend/e2e/wish.spec.ts` を作成する: 「おねがい」で5つの項目が出ること、項目を選ぶと確かめる画面になること、文なし・ありで送ると「職員さんに伝えました」が出て `/home` に戻り「職員さんに届いています」が出ること、「やめる」で何も送られないこと、「おねがい」から送るまで文なしで3回の操作であること(SC-002)、管理画面の通知と要望の画面に内容が出ること

### Implementation for User Story 2

- [ ] T032 [US2] `backend/app/schemas.py` に `WishCreate`(`submission_id`、`category` は `WishCategory`、`note` は1〜100文字で空白だけなら None)、`WishCreatedOut`(`id`)、`DeviceWishOut`(`id`、`category`、`note`、`status`、`created_at`)、`WishOut`(contracts/api.md の管理画面の形。`resident: {id, name}`、`done_by: {id, name} | None`)、`WishPageOut`(`items`、`has_more`)を足す。`DeviceHomeOut.wishes` を `list[DeviceWishOut]` にし、`NotificationsOut` に `open_wishes: int` を足す
- [ ] T033 [US2] `backend/app/services/wishes.py` を作成する。`create_wish(db, resident, body)`(記録と同じ `submission_id` の扱い。research R4)、`recent_wishes(db, resident_id)`(`created_at` が `clock.utcnow()` の24時間前より後のもの、新しい順)、`list_wishes(db, group_id, status, offset, limit)`(`open` は `created_at` の古い順、`done` は `done_at` の新しい順。同じ時刻は `id` で並べる。`limit + 1` 件を読んで `has_more` を求める。research R8)
- [ ] T034 [US2] `backend/app/routers/device_forms.py` に `POST /api/device/wishes` を足し、`GET /api/device/home` で `recent_wishes` を返す。`backend/app/routers/wishes.py` を作成して `GET /api/groups/{group_id}/wishes`(`status` は `open` または `done` の必須の問い合わせ、`offset` 0以上、`limit` 1〜100・既定50)を `CurrentMembership` で実装し、`backend/app/main.py` に登録する。`backend/tests/test_permissions.py` に2行を足す(`device_only(201)` と `members(200)`)
- [ ] T035 [US2] `backend/app/services/requests.py` の `notifications` で、グループの `status='open'` の要望の数を `open_wishes` として返す
- [ ] T036 [P] [US2] `frontend/src/components/WishForm.tsx` を作成する(client component)。contracts/screens.md の「要望の流れ」のとおり、5つの項目の大きなボタン、選ぶと確かめる画面(選んだ項目を大きく表示、`CountedTextarea` の上限100、「これでおくる」、小さな「もどる」と「やめる」)。`submission_id`、送信中の無効化、失敗時の再送の案内、401 の振り分けは `HealthCheckForm` と同じ。成功したら「職員さんに伝えました」を出して `/home` に戻る
- [ ] T037 [US2] `frontend/src/app/(resident)/wish/page.tsx` を作成し、端末の状態を確かめて `WishForm` を表示する
- [ ] T038 [US2] `frontend/src/app/(resident)/home/page.tsx` に「おねがい」の大きなボタン(`/wish` へ)と、24時間以内の要望の一覧(項目の言葉、短い文、状態の言葉。FR-027)を足す
- [ ] T039 [US2] `frontend/src/components/WishList.tsx` と `frontend/src/app/admin/groups/[id]/wishes/page.tsx` を作成し、未対応の要望を古い順に、利用者の名前、項目、短い文、送った日時(日本時間)とともに表示する。50件を超えたら「さらに表示」で続きを読み込み、ID で重複を除く。対応の操作は US3 で足す。`frontend/src/components/GroupNav.tsx` に「おねがい」を足す
- [ ] T040 [US2] `frontend/src/components/NotificationBanner.tsx` に「未対応のおねがいが N 件あります」と要望の画面へのリンクを足す
- [ ] T041 [US2] `frontend/e2e/resident-a11y.spec.ts` に `/wish` の各段階と、要望の一覧を足した `/home` の確認を足す

**Checkpoint**: US1 と US2 がそれぞれ単独で動く。利用者は体調と要望の両方を送れる(MVP)

---

## Phase 5: User Story 3 - 管理者が要望に対応する (Priority: P2)

**Goal**: 管理者が要望を対応済みにし、誤りなら未対応に戻せる。対応済みは別の一覧に出て、利用者の `/home` には「職員さんが対応しました」と出る

**Independent Test**: 管理者が要望を対応済みにすると、未対応の一覧と通知から消え、他の管理者にも対応済みとして見え、利用者の `/home` を開き直すと「職員さんが対応しました」が出ることを確かめる

### Tests for User Story 3 ⚠️

- [ ] T042 [P] [US3] `backend/tests/test_wishes.py` に試験を足す: `done` で `status`、`done_by`、`done_at` が入り、通知の数が減ること(FR-010)、すでに対応済みなら 409 `already_done`(FR-011)、`reopen` で未対応に戻り `done_by` と `done_at` が NULL になり通知に戻ること、未対応のものの `reopen` は 409 `already_open`、他のグループの要望の ID は 404 `not_found`、`GET ?status=done` が対応した日時の新しい順に対応した管理者の名前を返すこと、`GET /api/device/home` の状態が `done` に変わること
- [ ] T043 [P] [US3] `backend/tests/test_concurrency.py` に、2人の管理者が同じ要望を同時に対応済みにすると、片方だけが200で、もう片方が 409 `already_done` になる試験を足す(SC-006)
- [ ] T044 [P] [US3] `frontend/e2e/wish-admin.spec.ts` を作成する: 「対応済みにする」で未対応の一覧から消えて対応済みの一覧に管理者の名前と日時が出ること、通知の数が減ること、利用者の `/home` を開き直すと「職員さんが対応しました」が出ること、「未対応に戻す」で元に戻り利用者の表示も「職員さんに届いています」に戻ること、別の管理者のブラウザで古い画面から「対応済みにする」を押すと「ほかの管理者がすでに操作しました」が出て画面が取り直されること(SC-008)

### Implementation for User Story 3

- [ ] T045 [US3] `backend/app/services/wishes.py` に `mark_done(db, group_id, wish_id, admin)` と `reopen(db, group_id, wish_id)` を足す。`UPDATE ... WHERE id=? AND group_id=? AND status='open'`(戻すときは `status='done'`)の更新件数で最初の操作だけを有効にし、0件なら同じグループにあるかで 404 `not_found` と 409 `already_done`/`already_open` を分ける(research R5。001 の `decide_join_request` と同じ形)
- [ ] T046 [US3] `backend/app/routers/wishes.py` に `POST /api/groups/{group_id}/wishes/{wish_id}/done` と `/reopen` を足し、200 で要望1件(`WishOut`)を返す。`backend/tests/test_permissions.py` に2行を `members(200)` で足す
- [ ] T047 [US3] `frontend/src/components/WishList.tsx` と `frontend/src/app/admin/groups/[id]/wishes/page.tsx` に、対応済みの一覧(対応した日時の新しい順、対応した管理者の名前と日時、「さらに表示」)と、未対応の行の「対応済みにする」、対応済みの行の「未対応に戻す」を足す。409 では「ほかの管理者がすでに操作しました」を出して `router.refresh()`、404 は `isStaleView` で取り直す

**Checkpoint**: 要望が届き、対応され、その結果が利用者に返る

---

## Phase 6: User Story 4 - 管理者が利用者の体調の記録を見る (Priority: P2)

**Goal**: 管理者が、全員の記録を1つの画面で見て5つの条件で絞り込み、利用者ごとの記録も見られる。記録を確認済みにし、誤りなら未確認に戻せる。利用者一覧に今日の記録の有無が出る

**Independent Test**: 2つのグループの利用者がそれぞれ記録し、各グループの管理者が自分のグループの記録だけを見られること、「マイナスの答えを含む・未確認」に絞り込むとその記録だけが出ること、確認済みにすると通知から消えることを確かめる

### Tests for User Story 4 ⚠️

- [ ] T048 [P] [US4] `backend/tests/test_health_checks.py` に一覧と確認の試験を足す: `GET /api/groups/{id}/health-checks` が新しい順(同じ時刻は `id` 順)に、利用者の名前、答え、`has_negative`、自由記入、確認の状態を返すこと、`filter` の5種(`all`、`unconfirmed`、`negative`、`negative_unconfirmed`、`negative_confirmed`)がそれぞれ条件どおりの記録だけを返すこと(FR-028)、`resident_id` でその利用者の記録だけを返し、他のグループの利用者の ID は 404 `not_found` であること(FR-013、FR-024)、記録がない利用者は空の `items`、`limit` と `offset` と `has_more`(51件で `has_more` が true。research R8)、他のグループの記録を含まないこと、`confirm` で `confirmed_by` と `confirmed_at` が入り通知の数が減ること、確認済みの `confirm` は 409 `already_confirmed`、`unconfirm` で両方が NULL になり通知に戻ること、未確認の `unconfirm` は 409 `already_unconfirmed`、他のグループの記録の ID は 404(FR-014)、`GET /api/groups/{id}/residents` の `checked_today`(FR-016)
- [ ] T049 [P] [US4] `backend/tests/test_concurrency.py` に、2人の管理者が同じ記録を同時に確認済みにすると、片方だけが有効になる試験を足す(FR-014)
- [ ] T050 [P] [US4] `frontend/e2e/health-admin.spec.ts` を作成する: 通知のリンクから絞り込み済みの記録の画面が開くこと、5つのタブでの絞り込みと URL の `?filter=` が開き直しても残ること、マイナスの答えが目立って表示され自由記入の文も出ること、「確認済みにする」と「未確認に戻す」で表示と通知の数が変わること、409 で「ほかの管理者がすでに操作しました」が出ること、利用者一覧の「きょうの体調」の列と利用者ごとの記録の画面、記録のない利用者の「まだ記録がありません」
- [ ] T051 [P] [US4] `frontend/e2e/isolation.spec.ts` に、他のグループの記録の画面、利用者ごとの記録の画面、要望の画面の URL が404の画面になり、記録や要望が見えないことを足す(SC-004)

### Implementation for User Story 4

- [ ] T052 [US4] `backend/app/schemas.py` に `HealthCheckOut`(contracts/api.md の形。`resident: {id, name}`、`answers: [{question, answer, negative}]`、`confirmed_by: {id, name} | None`)と `HealthCheckPageOut` を足す。`ResidentOut` に `checked_today: bool` を足す
- [ ] T053 [US4] `backend/app/services/health_checks.py` に `list_health_checks(db, group_id, filter, resident_id, offset, limit)`(`resident_id` がこのグループの利用者でなければ 404 `not_found`。`limit + 1` 件で `has_more`)と、`confirm(db, group_id, check_id, admin)`、`unconfirm(db, group_id, check_id)` を足す。確認は `UPDATE ... WHERE confirmed_at IS NULL`、戻すときは `WHERE confirmed_at IS NOT NULL` の更新件数で最初の操作だけを有効にする(research R5)
- [ ] T054 [US4] `backend/app/routers/health.py` を作成し、`GET /api/groups/{group_id}/health-checks`(`filter` 既定 `all`、`resident_id` 任意、`offset` 0以上、`limit` 1〜100・既定50)、`POST .../health-checks/{check_id}/confirm`、`POST .../unconfirm` を `CurrentMembership` で実装する。`backend/app/main.py` に登録し、`backend/tests/test_permissions.py` に3行を `members(200)` で足す
- [ ] T055 [US4] `backend/app/routers/groups.py` の `list_residents` で、各利用者の `checked_today` を返す。利用者ごとに問い合わせず、`jst.today_start_utc()` 以降の記録がある `resident_id` の集合を1回の問い合わせで求める
- [ ] T056 [P] [US4] `frontend/src/components/HealthCheckList.tsx` を作成する。各行に利用者の名前(全員の画面のみ)、送った日時(日本時間)、すべての質問と答え(マイナスの答えは色と記号で目立たせる。色だけに頼らない)、自由記入の文、確認の状態と「確認済みにする」または「未確認に戻す」(確認済みなら確認した管理者の名前と日時)。「さらに表示」で次の50件を読み込み、ID で重複を除く。409 と 404 の扱いは T047 と同じ
- [ ] T057 [US4] `frontend/src/app/admin/groups/[id]/health/page.tsx` を作成する。5つの絞り込みのタブを `?filter=` で切り替え、`HealthCheckList` を表示する。`GroupNav` と `GroupSwitcher` を置く
- [ ] T058 [US4] `frontend/src/app/admin/groups/[id]/residents/[residentId]/health/page.tsx` を作成する。利用者の名前を見出しにして、その利用者の記録を `HealthCheckList` で表示し、記録がなければ「まだ記録がありません」を出す。グループの切り替えでは、移動先のグループの全員の記録の画面(`/health`)に移す(contracts/screens.md)
- [ ] T059 [US4] `frontend/src/app/admin/groups/[id]/page.tsx` の利用者一覧に「きょうの体調」の列(あり/なし)と、各利用者の記録の画面へのリンクを足す。`frontend/src/components/GroupNav.tsx` に「体調の記録」を足す。`frontend/src/components/GroupSwitcher.tsx` が新しい画面(`/health`、`/wishes`、`/health-questions`)でも同じ画面に移り、利用者ごとの記録の画面からは `/health` に移ることを確かめ、必要なら直す
- [ ] T060 [US4] `frontend/src/components/NotificationBanner.tsx` の未確認の記録の通知に、`/health?filter=unconfirmed` へのリンクと、マイナスの答えを含むものの `/health?filter=negative_unconfirmed` へのリンクを足す

**Checkpoint**: 管理者が記録を見て、絞り込み、確認できる

---

## Phase 7: User Story 5 - 管理者がグループの毎日の質問を変える (Priority: P3)

**Goal**: 管理者が、グループの質問の言葉、答え、どの答えがマイナスかを作り変えられる。保存した変更は、そのあとに記録を始めた利用者から使われる

**Independent Test**: 管理者が質問を1つ追加してマイナスの答えを設定し、そのグループの利用者がその質問に答えられること、マイナスの答えを選ぶと管理画面で目立って表示されること、他のグループの質問は変わらないことを確かめる

### Tests for User Story 5 ⚠️

- [ ] T061 [P] [US5] `backend/tests/test_health_questions.py` を作成する: `GET /api/groups/{id}/health-questions` が既定の3問と `version: 1` を返すこと(新しいグループ、`Factory.group`)、`PUT` で版が1つ上がり `created_by` が入ること、検証(質問0問と6問は 422、答え1個と5個は 422、質問41文字と答え13文字は 422、40文字と12文字は通る、空白だけの言葉は 422、同じ質問の中の答えの重複は 422、マイナスの答えが0個の質問は通る。FR-029、FR-030)、`base_version` が古ければ 409 `questions_changed` で何も変わらないこと、他のグループの質問が変わらないこと、変更の後の `GET /api/device/health-questions` が新しい版を返すこと(FR-032)、古い版で答えた記録が変更の後も送った時点の質問と答えで一覧に出ること(FR-031)
- [ ] T062 [P] [US5] `backend/tests/test_concurrency.py` に、同じ `base_version` から2人が同時に保存すると、片方だけが200で、もう片方が 409 `questions_changed` になる試験を足す(research R5)
- [ ] T063 [P] [US5] `frontend/e2e/health-questions.spec.ts` を作成する: 質問の追加、削除、上下の並べ替え、答えの追加と削除、マイナスの答えのチェック、5問のときに追加できず1問のときに削除できないことの表示、保存の後に利用者の「きょうの体調」に新しい質問が出ること、別の管理者が先に保存していると「ほかの管理者が質問を変更しました」が出て入力が残ること

### Implementation for User Story 5

- [ ] T064 [US5] `backend/app/schemas.py` に `HealthQuestionIn`(`text` 1〜40文字、`choices` は2〜4個の `{text: 1〜12文字, negative: bool}`、同じ質問の中で `text` の重複を許さない)、`HealthQuestionSetIn`(`base_version: int`、`questions` は1〜5個)、`HealthQuestionSetOut`(`version`、`questions`)を足す。文字数は NFC と前後の空白の除去の後に数える
- [ ] T065 [US5] `backend/app/services/health_questions.py` に `save_question_set(db, group_id, body, admin)` を足す。data-model.md の「質問を保存する」の順に、今の版と `base_version` が違えば 409 `questions_changed`、`version + 1` の行を追加し、UNIQUE の違反(`IntegrityError`)も 409 `questions_changed` にする
- [ ] T066 [US5] `backend/app/routers/health.py` に `GET /api/groups/{group_id}/health-questions` と `PUT` を `CurrentMembership` で足す(メンバーも変更できる。001 の FR-041)。`backend/tests/test_permissions.py` に2行を `members(200)` で足す(PUT の本文は今の版の `base_version` と既定の3問を `World.values` から作る)
- [ ] T067 [US5] `frontend/src/components/HealthQuestionsEditor.tsx` を作成する(client component)。質問の追加(5問まで)、削除(1問は残す)、上下の並べ替え、質問と答えの言葉の入力(`textLength` で40文字・12文字を超えさせない)、答えの追加と削除(2〜4個)、各答えの「マイナスの答え」のチェック、「保存」。保存した変更はそのあとに記録を始めた利用者から使われることを書く。409 `questions_changed` では T013 の文言を出し、入力を消さない
- [ ] T068 [US5] `frontend/src/app/admin/groups/[id]/health-questions/page.tsx` を作成し、今の質問を取得して `HealthQuestionsEditor` を表示する。`frontend/src/components/GroupNav.tsx` に「毎日の質問」を足す

**Checkpoint**: すべてのユーザーストーリーが単独で動く

---

## Phase 8: Polish & Cross-Cutting Concerns

**Purpose**: 展示デモの通し、文書、最終確認

- [ ] T069 `frontend/e2e/demo.spec.ts` の展示デモの通しに、利用者の体調の記録、要望の送信、管理画面での通知の確認、要望を対応済みにする操作を足す。質問の変更は含めない(quickstart.md の「展示での運用の注意」)。`npx playwright test e2e/demo.spec.ts --repeat-each=5` で5回連続で通ることを確かめる(SC-007)
- [ ] T070 [P] `README.md` の機能の一覧に、体調の記録、要望、毎日の質問の設定を足す(`README.md` は main への直接コミットも許されるが、ここでは機能ブランチで変更する)
- [ ] T071 [P] `specs/005-health-requests/contracts/api.md` と `contracts/screens.md` を、実装で決めた細部(エラーコード、問い合わせの項目、文言)と食い違いがないか見直し、違いがあれば文書か実装を直す
- [ ] T072 全体の自動試験と静的検査を実行する(`docker compose exec backend uv run pytest`、`uv run ruff check .`、`docker compose exec frontend npm run lint`、`npx tsc --noEmit`、`npx playwright test`)
- [ ] T073 `specs/005-health-requests/quickstart.md` の手動の確認シナリオ1〜5を実行し、結果を記録する。可能ならスマホの実機でも `/home`、`/health`、`/wish` を確かめる(001 の quickstart の「スマホの実機で試す」)

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (Phase 1)**: すぐ始められる
- **Foundational (Phase 2)**: Setup の後。すべてのユーザーストーリーの前提
- **US1(Phase 3)と US2(Phase 4)**: Foundational の後。互いに独立。ただし `backend/app/schemas.py`、`backend/app/routers/device_forms.py`、`backend/app/services/requests.py`、`frontend/src/app/(resident)/home/page.tsx`、`NotificationBanner.tsx` を両方が変更するので、同じ worktree では順に行う
- **US3(Phase 5)**: US2 の後(要望の保存と一覧を使う)
- **US4(Phase 6)**: US1 の後(記録の保存を使う)
- **US5(Phase 7)**: Foundational の後なら始められるが、受け入れの確認(新しい質問に答える、管理画面で目立つ表示)に US1 と US4 を使うので、その後に行う
- **Polish (Phase 8)**: すべてのストーリーの後

### User Story Dependencies

```text
Foundational ─┬─▶ US1 ──▶ US4 ──▶ US5
              └─▶ US2 ──▶ US3
```

### Within Each User Story

- 試験を先に書き、失敗することを確かめる
- schemas → services → routers(と permissions の表)→ 画面の順
- 各ストーリーの Checkpoint で、そのストーリーの試験がすべて通ることを確かめてから次へ進む

### Parallel Opportunities

- Phase 2: T002、T005、T006、T010〜T014 は並列にできる。T003 → T004、T003 → T007 → T008 → T009 は順に行う
- 各ストーリーの試験のタスク([P])は並列に書ける
- US1 → US4 と US2 → US3 は、別の worktree なら並列に進められる(上の共有ファイルの衝突に注意)

---

## Parallel Example: User Story 1

```text
# US1 の試験をまとめて書く
Task: "T015 backend/tests/test_health_checks.py に記録の受け付けの試験"
Task: "T016 backend/tests/test_device_access.py に端末の 401 の試験"
Task: "T017 backend/tests/test_concurrency.py に同じ submission_id の同時送信の試験"
Task: "T018 backend/tests/test_notifications.py に未確認の記録の数の試験"
Task: "T019 frontend/e2e/health-check.spec.ts"
```

## Parallel Example: User Story 4

```text
Task: "T048 backend/tests/test_health_checks.py に一覧と確認の試験"
Task: "T049 backend/tests/test_concurrency.py に同時の確認済みの試験"
Task: "T050 frontend/e2e/health-admin.spec.ts"
Task: "T051 frontend/e2e/isolation.spec.ts に他グループの画面の試験"
```

---

## Implementation Strategy

### MVP First

1. Phase 1〜2 を終える
2. Phase 3(US1)を終え、体調の記録が送れて通知に数が出ることを確かめる
3. Phase 4(US2)を終え、要望も送れることを確かめる。ここまでが MVP(spec の P1 の2つ)
4. 展示で見せられる状態か、quickstart のシナリオ1と2で確かめる

### Incremental Delivery

1. US1 + US2(P1): 利用者が体調と要望を送れる
2. US3 + US4(P2): 管理者が対応し、確認できる。展示デモの通し(SC-007)はここで揃う
3. US5(P3): グループごとの質問の変更
4. Polish: デモの通しの試験、文書の見直し

---

## Notes

- [P] のタスクは別のファイルで、未完了のタスクに依存しない
- 1タスク ≒ 1コミット。コミットのメッセージは日本語の Conventional Commits(例: `feat(backend): 体調の記録の受け付けAPIを追加`)
- `test_permissions.py` は、API を足したタスクの中で表を更新する。表がないと試験が失敗するため、後回しにしない
- 二重の送信、同時操作、日付の境目は backend の試験で確かめ、Playwright では扱わない(plan.md)

## Phase 9: Convergence

- [ ] T074 `frontend/src/components/HealthCheckForm.tsx` の答えのボタンと「これでおくる」を、001 の `useHydrated`(`frontend/src/lib/hydration.ts`)で画面の準備ができるまで押せないようにする。JS の読み込みが遅いスマホで、準備の前に押した答えが黙って失われないようにするため。`frontend/e2e/before-hydration.spec.ts` に、JS の読み込みを遅らせても `/health` で答えて送れることの確認を足す per FR-017(partial)
