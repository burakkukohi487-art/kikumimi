# API Contract: 管理者認証と所属管理

ブラウザからは同一オリジンの `/api/*` を呼ぶ。本文は JSON。エラーは次の形で返し、表示する文言は frontend が持つ。

```json
{ "error": { "code": "invalid_credentials" } }
```

## 権限の表記

| 表記 | 条件 | 満たさない場合 |
|---|---|---|
| 公開 | なし | |
| ログイン | 有効な管理者の Cookie | 401 `not_authenticated` |
| 所属 | ログインかつそのグループに所属 | 404 `not_found` |
| オーナー | 所属かつ `owner` | 403 `owner_required` |
| 端末 | 有効な端末の Cookie | 401 `device_not_found` |

## 管理者アカウント

| メソッドとパス | 権限 | 本文 | 成功 | 主なエラー |
|---|---|---|---|---|
| POST `/api/auth/register` | 公開 | `name`, `email`, `password` | 201、Cookie 発行 | 409 `email_taken`、409 `device_in_use`、422 `validation_error` |
| POST `/api/auth/login` | 公開 | `email`, `password` | 200、Cookie 発行 | 401 `invalid_credentials`、409 `device_in_use` |

register と login は、利用者として利用中(登録済みまたは確認待ち)の端末の Cookie があれば、メールアドレスやパスワードを確かめる前に 409 `device_in_use` を返す(FR-044、R19)。
| POST `/api/auth/logout` | ログイン | なし | 204、Cookie 削除 | |
| GET `/api/auth/me` | ログイン | なし | 200 `{id, name, email}` | |

## グループ

| メソッドとパス | 権限 | 本文 | 成功 |
|---|---|---|---|
| GET `/api/groups` | ログイン | なし | 200 `[{id, name, role}]` |
| POST `/api/groups` | ログイン | `name` | 201 `{id, name, role}` |
| GET `/api/groups/{id}` | 所属 | なし | 200 `{id, name, role}` |
| GET `/api/groups/{id}/residents` | 所属 | なし | 200 `[{id, name, created_at}]` |
| DELETE `/api/groups/{id}/residents/{residentId}` | 所属 | なし | 204(他のグループや存在しない ID は 404 `not_found`) |
| GET `/api/groups/{id}/notifications` | 所属 | なし | 200 下記 |

通知の例:

```json
{
  "pending_join_requests": 1,
  "pending_name_requests": 2,
  "disabled_entries": ["resident"]
}
```

`pending_join_requests` はオーナーにのみ実数を返し、メンバーには0を返す。

## メンバーと権限

| メソッドとパス | 権限 | 本文 | 成功 | 主なエラー |
|---|---|---|---|---|
| GET `/api/groups/{id}/members` | 所属 | なし | 200 `[{admin_id, name, email, role}]` | |
| PUT `/api/groups/{id}/members/{adminId}/role` | オーナー | `role` | 200 | 409 `last_owner` |
| DELETE `/api/groups/{id}/members/{adminId}` | オーナー | なし | 204 | 404 `not_found`、409 `last_owner` |
| POST `/api/groups/{id}/leave` | 所属 | なし | 204 | 409 `last_owner` |

除外と脱退(FR-046)も、役割の変更と同じくグループの行をロックしてからオーナーの人数を数え、最後の1名のオーナーは外さない。オーナーが自分自身を指定した DELETE は脱退と同じに扱う。

役割の変更は、グループの行をロックしてから、操作者がまだオーナーかを確かめ直す。ロックを待つ間に別のオーナーが操作者の権限を取り消していた場合は、403 `owner_required` を返す。

## 入口とコードの管理

| メソッドとパス | 権限 | 本文 | 成功 |
|---|---|---|---|
| GET `/api/groups/{id}/entries` | 所属 | なし | 200 下記 |
| POST `/api/groups/{id}/entries/resident/issue` | 所属 | なし | 200 |
| POST `/api/groups/{id}/entries/resident/disable` | 所属 | なし | 200 |
| POST `/api/groups/{id}/entries/admin/issue` | オーナー | なし | 200 |
| POST `/api/groups/{id}/entries/admin/disable` | オーナー | なし | 200 |

応答の例(`admin` はオーナーにのみ含める):

```json
{
  "resident": {
    "url": "http://192.168.0.10:3000/e/<entry_token>",
    "prefilled_url": "http://192.168.0.10:3000/e/<entry_token>?code=ab12cd",
    "code": "ab12cd",
    "status": "active",
    "disabled_reason": null
  },
  "admin": {
    "url": "http://192.168.0.10:3000/admin/e/<entry_token>",
    "code": null,
    "status": "not_issued",
    "expires_at": null,
    "disabled_reason": null
  }
}
```

`status` は `not_issued`、`active`、`disabled` のいずれか。有効期限を過ぎた管理者用のコードは、`code` と `expires_at` を `null` にして `not_issued` として返す(FR-048)。期限切れのコードは使えないので、表示しても混乱を招くだけだからである。

`prefilled_url` はコード入りの入口(FR-042)で、利用者用にのみ含める。`status` が `active` のときだけ値を持ち、それ以外は `null` とする。

## 入口からの入力

| メソッドとパス | 権限 | 本文 | 成功 |
|---|---|---|---|
| GET `/api/entries/{token}` | 公開 | なし | 200 `{kind}` |
| POST `/api/entries/{token}/resident` | 公開 | `name`, `code` | 下記 |
| GET `/api/entries/{token}/join` | ログイン | なし | 下記 |
| POST `/api/entries/{token}/join` | ログイン | `code` | 下記 |

入口が存在しない、または種別が違う場合は 404 `not_found` を返す。グループ名は返さない(FR-040)。

**`/resident` の応答**

| 状況 | 応答 |
|---|---|
| 新しい名前で登録 | 201 `{state:"registered", name}`、端末の Cookie 発行 |
| 同名があり申請を作成 | 202 `{state:"pending"}`、端末の Cookie 発行 |
| コードの誤り | 400 `invalid_code` |
| 入力により無効化、または有効なコードなし | 409 `code_unavailable` |
| 管理者としてログイン中のブラウザ | 409 `admin_logged_in`(コードを照合せず、入力ミスにも数えない。FR-044) |
| 端末がすでに登録済みまたは確認待ち | 409 `device_busy` |
| ユーザー名の形式が不正 | 422 `validation_error` |

**GET `/join` の応答**(コードを入力する前の、自分の状態。FR-045)

| 状況 | 応答 |
|---|---|
| すでに所属 | 200 `{status:"already_member", group_name, group_id}` |
| 未処理の申請あり | 200 `{status:"pending", group_name}` |
| どちらでもない(却下された場合を含む) | 200 `{status:"none"}`(グループ名は返さない) |

**`/join` の応答**

| 状況 | 応答 |
|---|---|
| 申請を作成、または未処理の申請あり | 202 `{group_name, status:"pending"}` |
| すでに所属 | 200 `{group_name, status:"already_member"}` |
| コードの誤り | 400 `invalid_code` |
| 入力により無効化、または有効なコードなし | 409 `code_unavailable` |

## 参加申請

| メソッドとパス | 権限 | 成功 | 主なエラー |
|---|---|---|---|
| GET `/api/me/join-requests` | ログイン | 200 `[{id, group_name, status, created_at}]`(グループごとに最新の1件) | |
| GET `/api/groups/{id}/join-requests` | オーナー | 200 `[{id, name, email, created_at}]`(未処理のみ) | |
| POST `/api/groups/{id}/join-requests/{requestId}/approve` | オーナー | 200 | 409 `already_decided` |
| POST `/api/groups/{id}/join-requests/{requestId}/reject` | オーナー | 200 | 409 `already_decided` |

## 同名の申請

| メソッドとパス | 権限 | 成功 | 主なエラー |
|---|---|---|---|
| GET `/api/groups/{id}/name-requests` | 所属 | 200 `[{id, name, created_at}]`(未処理のみ) | |
| POST `/api/groups/{id}/name-requests/{requestId}/approve` | 所属 | 200 | 409 `already_decided`、409 `device_expired`(申請した端末が有効期間を過ぎている。何も変えず、却下を促す) |
| POST `/api/groups/{id}/name-requests/{requestId}/reject` | 所属 | 200 | 409 `already_decided` |

## 端末

| メソッドとパス | 権限 | 本文 | 成功 |
|---|---|---|---|
| GET `/api/device` | 公開 | なし | 200 下記 |
| POST `/api/device/touch` | 端末 | なし | 204、Cookie の期限を延長(`expires_at` を超えない) |
| POST `/api/device/switch` | 端末 | なし | 200 `{entry_token}`、登録を解除 |
| POST `/api/device/withdraw` | 端末 | なし | 200 `{entry_token}`、申請を取り下げ |
| POST `/api/device/acknowledge` | 端末 | なし | 200 `{entry_token}`、却下の案内を確認済みにする |

`GET /api/device` の応答:

| `state` | その他の項目 |
|---|---|
| `none` | なし |
| `registered` | `name` |
| `pending` | なし |
| `rejected` | `entry_token` |
| `unregistered` | `entry_token` |

確認待ちと却下の応答には、既存の利用者の情報を含めない(FR-030)。

端末の有効期間(`DEVICE_TTL_MINUTES`)を過ぎた端末は、`GET /api/device` で `none` を返し、権限が「端末」の API では 401 `device_not_found` を返す。

却下の案内は、端末が別の名前でコードの照合を通り、新しく登録または申請したときに、`POST /api/entries/{token}/resident` の中で確認済みにする。画面は送信の前に `acknowledge` を呼ばない。先に確認済みにすると、コードの誤りなどで始められなかったときにも案内が消え、開き直しても戻らないためである(FR-028)。`acknowledge` は、案内を明示的に確認済みにするための API として残す。`withdraw`、`switch`、`acknowledge` は、対象がなくても 200 を返す。
