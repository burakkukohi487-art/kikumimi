# Data Model: 体調記録・要望フォーム

001 の [data-model.md](../001-admin-auth/data-model.md) の約束をそのまま使う。文字コードは `utf8mb4`、ID は UUIDv4(`CHAR(36)`)、日時はタイムゾーンなしの UTC で秒まで保存する。マイグレーションは `0002` として追加する。

## テーブル

### health_question_sets(毎日の質問の版)

グループの質問の一式を、版ごとに1行で持つ。行は追加するだけで、変更も削除もしない(research R2)。

| 列 | 型 | 制約・ルール |
|---|---|---|
| id | CHAR(36) | PK |
| group_id | CHAR(36) | FK → care_groups |
| version | INT | 1から始まり、保存のたびに1つ上げる。`(group_id, version)` で UNIQUE |
| questions | JSON | 下記の形。backend が保存の前に検証する |
| created_at | DATETIME | |
| created_by | CHAR(36) NULL | FK → admins。既定の質問(版1)は NULL |

`questions` の形:

```json
[
  {
    "text": "体の調子",
    "choices": [
      { "text": "げんき", "negative": false },
      { "text": "ふつう", "negative": false },
      { "text": "つらい", "negative": true }
    ]
  }
]
```

検証のルール(FR-029、FR-030):

| 項目 | ルール |
|---|---|
| 質問の数 | 1〜5問 |
| 質問の言葉 | NFC に正規化し、前後の空白(全角を含む)を除いて1〜40文字 |
| 答えの数 | 各質問に2〜4個 |
| 答えの言葉 | 同じ正規化をして1〜12文字。同じ質問の中で重複しない |
| マイナスの答え | 各答えに `negative`(真偽値)。マイナスの答えが0個の質問も作れる |

グループの今の質問は、`version` が最大の行とする。グループを作るときに、既定の3問(spec の FR-002)を版1として同じトランザクションで作る。マイグレーションでは、既存のすべてのグループに版1を作る。

### health_checks(体調の記録)

| 列 | 型 | 制約・ルール |
|---|---|---|
| id | CHAR(36) | PK |
| group_id | CHAR(36) | FK → care_groups。送ったときの利用者のグループ。一覧と通知を数えるために持つ |
| resident_id | CHAR(36) | FK → residents |
| submission_id | CHAR(36) | `(resident_id, submission_id)` で UNIQUE(research R4) |
| question_set_id | CHAR(36) | FK → health_question_sets。答えた版 |
| answers | JSON | 下記の形。送った時点の質問の言葉、答えの言葉、マイナスかどうかの写し(FR-031) |
| has_negative | BOOLEAN | `answers` にマイナスの答えが1つでもあれば true |
| note | VARCHAR(200) NULL | 自由記入。NFC に正規化し、前後の空白を除いて1〜200文字。空白だけなら NULL(FR-033) |
| created_at | DATETIME | 送った日時 |
| confirmed_by | CHAR(36) NULL | FK → admins |
| confirmed_at | DATETIME NULL | NULL なら未確認 |

`answers` の形:

```json
[
  { "question": "体の調子", "answer": "つらい", "negative": true },
  { "question": "よく眠れましたか", "answer": "ふつう", "negative": false }
]
```

索引: `(group_id, created_at)`(全員の記録の一覧)、`(group_id, confirmed_at)`(通知を数える)、`(resident_id, created_at)`(利用者ごとの記録と、今日の記録の有無)。

状態の移り変わり(FR-006、FR-014):

```text
保存 ──▶ 未確認 ──管理者が確認済みにする──▶ 確認済み
           ▲                                   │
           └──────管理者が未確認に戻す──────────┘
```

- すべての記録を未確認で保存する。マイナスの答えの有無は状態に影響しない。
- 確認済みにするときは `confirmed_by` と `confirmed_at` を入れ、未確認に戻すときは両方を NULL にする。
- 確認済みにする操作は `UPDATE ... WHERE confirmed_at IS NULL`、未確認に戻す操作は `WHERE confirmed_at IS NOT NULL` の更新件数で、最初の操作だけを有効にする(research R5)。

### wishes(要望)

| 列 | 型 | 制約・ルール |
|---|---|---|
| id | CHAR(36) | PK |
| group_id | CHAR(36) | FK → care_groups |
| resident_id | CHAR(36) | FK → residents |
| submission_id | CHAR(36) | `(resident_id, submission_id)` で UNIQUE(research R4) |
| category | ENUM('talk','drink','room_temp','health','other') | 下記の表 |
| note | VARCHAR(100) NULL | 短い文。NFC に正規化し、前後の空白を除いて1〜100文字。空白だけなら NULL(FR-026) |
| status | ENUM('open','done') | `open` は未対応 |
| created_at | DATETIME | 送った日時 |
| done_by | CHAR(36) NULL | FK → admins |
| done_at | DATETIME NULL | |

`category` と表示する言葉(FR-008。言葉は frontend が持つ):

| 値 | 表示 |
|---|---|
| talk | 話を聞いてほしい |
| drink | 飲み物がほしい |
| room_temp | 部屋が暑い・寒い |
| health | 体のことで相談したい |
| other | そのほか |

索引: `(group_id, status, created_at)`(要望の一覧と通知)、`(resident_id, created_at)`(利用者画面の24時間以内の要望)。

状態の移り変わり(FR-009〜011):

```text
保存 ──▶ open(未対応) ──管理者が対応済みにする──▶ done(対応済み)
              ▲                                       │
              └─────────管理者が未対応に戻す──────────┘
```

- 対応済みにするときは `done_by` と `done_at` を入れ、未対応に戻すときは両方を NULL にする。
- 対応済みにする操作は `UPDATE ... WHERE status='open'`、未対応に戻す操作は `WHERE status='done'` の更新件数で、最初の操作だけを有効にする(research R5)。

## 既存のテーブルへの影響

| テーブルと処理 | 変更 |
|---|---|
| care_groups の作成(`services/memberships.py` の `create_group`) | 同じトランザクションで、既定の質問の版1を作る |
| residents の登録解除(`services/requests.py` の `remove_resident`) | 利用者の行を消す前に、その利用者の `health_checks` と `wishes` を削除する(FR-022) |
| admins | 変更なし。グループから外れた管理者も行は残るので、`confirmed_by` と `done_by` の名前はそのまま表示できる |

## 導き出す値

| 値 | 求め方 |
|---|---|
| 今日の記録があるか(FR-005、FR-016) | 利用者の `health_checks` に、`created_at` が「日本時間の今日の0時」(UTC に直した値)以降の行があるか(research R6) |
| 利用者画面の要望(FR-027) | 利用者の `wishes` のうち、`created_at` が今から24時間以内のもの。新しい順 |
| 通知(FR-015) | 未対応の要望の数(`status='open'`)、未確認の記録の数(`confirmed_at IS NULL`)、そのうち `has_negative` のものの数。どれもグループで数える |

## 主な処理の順序

### 体調の記録を受け付ける(FR-001〜006、FR-019、FR-033)

1. 端末の Cookie から、有効期間内の端末と、結びついた利用者を求める。どちらかがなければ 401 `device_not_found`(FR-023)。
2. 同じ利用者の同じ `submission_id` の記録があれば、それを返す(保存しない)。
3. 送られた版の ID が、利用者のグループの版であることを確かめる。違えば 422 `validation_error`。今の版でなくてもよい(答えている途中の変更。spec の Edge Cases)。
4. 答えの数がその版の質問の数と同じで、各番号がその質問の答えの範囲にあることを確かめる。
5. 質問の言葉、答えの言葉、マイナスかどうかを版から写し、`has_negative` を求めて、未確認で保存する。
6. 2と5の間に同じ `submission_id` が届いて UNIQUE に違反したら、先に保存された記録を返す。

### 質問を保存する(FR-029〜032)

1. 送られた質問を検証する(上の表)。
2. グループの今の版を求め、送られた `base_version` と違えば 409 `questions_changed`。
3. 版の番号を1つ上げた行を追加する。同時の保存で UNIQUE に違反したら 409 `questions_changed`。
