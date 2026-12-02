# Data Model: 管理者認証と所属管理

文字コードは `utf8mb4`。ID は UUIDv4(`CHAR(36)`)、日時は UTC で保存する。

## テーブル

### admins(管理者)

| 列 | 型 | 制約・ルール |
|---|---|---|
| id | CHAR(36) | PK |
| email | VARCHAR(254) | UNIQUE。小文字に正規化し、形式を検証する(FR-002) |
| name | VARCHAR(20) | 名前(ニックネーム)。UNIQUE にしない。NFC に正規化し、前後の空白(全角を含む)を除いて1〜20文字(FR-043) |
| password_hash | VARCHAR(255) | Argon2id(FR-004)。元のパスワードは8〜128文字(FR-003) |
| created_at | DATETIME | |

### admin_sessions(ログイン状態)

| 列 | 型 | 制約・ルール |
|---|---|---|
| id | CHAR(36) | PK |
| admin_id | CHAR(36) | FK → admins |
| token_hash | CHAR(64) | UNIQUE。トークンの SHA-256 |
| expires_at | DATETIME | 発行から7日(FR-006) |
| created_at | DATETIME | |

1人の管理者が複数の行を持てる(複数の端末で同時にログインできる)。

### care_groups(管理グループ)

`GROUPS` は MySQL の予約語なので、この名前にする。

| 列 | 型 | 制約・ルール |
|---|---|---|
| id | CHAR(36) | PK |
| name | VARCHAR(50) | 前後の空白を除いて1〜50文字 |
| created_at | DATETIME | |

作成時に、作成者の `owner` の所属と、`group_entries` 2行(利用者用はコードあり、管理者用はコードなし)を同じトランザクションで作る(FR-007、FR-014)。

### memberships(所属)

| 列 | 型 | 制約・ルール |
|---|---|---|
| group_id | CHAR(36) | PK、FK → care_groups |
| admin_id | CHAR(36) | PK、FK → admins |
| role | ENUM('owner','member') | 各グループに `owner` が1名以上(FR-037) |
| created_at | DATETIME | |

複合 PK で重複した所属を防ぐ(FR-013)。

### group_entries(入口と現在のコード)

| 列 | 型 | 制約・ルール |
|---|---|---|
| id | CHAR(36) | PK |
| group_id | CHAR(36) | FK → care_groups |
| kind | ENUM('resident','admin') | `(group_id, kind)` で UNIQUE |
| entry_token | VARCHAR(43) | UNIQUE。128ビットのランダム値。変更しない(FR-039、FR-040) |
| code | CHAR(6) NULL | UNIQUE。`[a-z0-9]{6}`。無効なら NULL(FR-010) |
| expires_at | DATETIME NULL | 管理者用のみ。発行から30分(FR-011) |
| failed_attempts | TINYINT | 既定0。発行と成功で0に戻す(FR-035) |
| disabled_reason | ENUM('manual','too_many_failures') NULL | 無効化の理由 |
| code_issued_at | DATETIME NULL | |

コードの状態は次のように判定する。

| 状態 | 条件 | 入力の扱い |
|---|---|---|
| 未発行 | `code` が NULL、`disabled_reason` が NULL | 受け付けない。回数に数えない |
| 有効 | `code` あり、期限なしまたは期限内 | 照合する |
| 期限切れ | `code` あり、`expires_at` を過ぎた | 受け付けない。回数に数えない |
| 無効 | `code` が NULL、`disabled_reason` あり | 受け付けない。回数に数えない |

```text
未発行 ──発行──▶ 有効 ──30分経過(管理者用のみ)──▶ 期限切れ
                  │ ▲                                  │
         無効化、 │ └──────────再発行────────────────┘
       5回連続ミス ▼ │
                 無効 ──再発行──▶ 有効
```

### residents(利用者)

| 列 | 型 | 制約・ルール |
|---|---|---|
| id | CHAR(36) | PK |
| group_id | CHAR(36) | FK → care_groups |
| name | VARCHAR(20) | 照合順序 `utf8mb4_bin`。NFC に正規化し、前後の空白を除いて1〜20文字。`(group_id, name)` で UNIQUE(FR-018) |
| created_at | DATETIME | 登録日として表示する |

### devices(端末)

| 列 | 型 | 制約・ルール |
|---|---|---|
| id | CHAR(36) | PK |
| token_hash | CHAR(64) | UNIQUE。トークンの SHA-256 |
| resident_id | CHAR(36) NULL | UNIQUE、FK → residents(FR-020)。NULL は登録なし |
| last_entry_id | CHAR(36) | FK → group_entries。切り替えや解除の後に同じ入口へ戻すため |
| created_at | DATETIME | |
| last_seen_at | DATETIME | |
| expires_at | DATETIME NULL | `DEVICE_TTL_MINUTES` を設定していれば、作成時刻にその分を足した値。延長しない(FR-019)。NULL は期限なし |

端末の状態は次の順に判定する。

| 状態 | 条件 | 表示する画面 |
|---|---|---|
| none | Cookie なし、一致する行なし、または `expires_at` を過ぎた | 入口の案内 |
| registered | `resident_id` あり | 利用者画面 |
| pending | 確認待ちの `name_requests` あり | 確認待ち |
| rejected | 最新の `name_requests` が却下で、`acknowledged_at` が NULL | 別の名前の入力の案内 |
| unregistered | 上記以外 | 同じ入口の入力画面 |

### join_requests(参加申請)

| 列 | 型 | 制約・ルール |
|---|---|---|
| id | CHAR(36) | PK |
| group_id | CHAR(36) | FK → care_groups |
| admin_id | CHAR(36) | FK → admins |
| status | ENUM('pending','approved','rejected') | |
| created_at | DATETIME | |
| decided_by | CHAR(36) NULL | FK → admins |
| decided_at | DATETIME NULL | |

同じ管理者とグループの未処理の申請は1件のみとする。入口の行ロックの中で確認する。

```text
pending ──オーナーが承認──▶ approved(member の所属を作成)
pending ──オーナーが却下──▶ rejected(有効なコードで再申請できる)
```

### name_requests(同名の申請)

| 列 | 型 | 制約・ルール |
|---|---|---|
| id | CHAR(36) | PK |
| group_id | CHAR(36) | FK → care_groups |
| resident_id | CHAR(36) | FK → residents |
| device_id | CHAR(36) | FK → devices |
| status | ENUM('pending','approved','rejected','withdrawn') | |
| created_at | DATETIME | |
| decided_by | CHAR(36) NULL | FK → admins |
| decided_at | DATETIME NULL | |
| acknowledged_at | DATETIME NULL | 却下の案内を端末が確認した日時 |

1台の端末の未処理の申請は1件のみとする。

```text
pending ──管理者が承認──▶ approved(旧端末の resident_id を NULL にし、申請した端末に設定)
pending ──管理者が却下──▶ rejected(端末に別の名前の入力を案内)
pending ──端末が取り下げ──▶ withdrawn
```

処理は `UPDATE ... WHERE status='pending'` で行い、最初の処理だけを有効にする(FR-026)。複数を承認した場合は、後の承認で端末が置き換わる。

## 主な処理の順序

### 入口からの入力(利用者)

1. ユーザー名の形式を検証する。不正なら回数に数えず返す。
2. `group_entries` の行をロックする。
3. 期限を過ぎた端末は、端末がないものとして扱う(新しい端末を作る)。端末が登録済みまたは確認待ちなら `device_busy` を返す。回数には数えない。ロックの中で確認するので、同じ端末から同時に送信されても利用者や申請は重複しない(FR-020)。
4. コードが有効でなければ `code_unavailable` を返す。
5. コードが一致しなければ回数を増やす。5回に達したら `code` を NULL、`disabled_reason` を `too_many_failures` にする。
6. コードが一致したら回数を0に戻す。
7. 同名がなければ利用者を作成して端末に結びつける。同名があれば申請を作成する。

### 最後のオーナーの保護

1. `care_groups` の行をロックする。
2. `owner` の人数を数え、対象が最後の1名なら拒否する。
3. 役割を変更する。
