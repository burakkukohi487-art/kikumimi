# API Contract: 体調記録・要望フォーム

001 の [contracts/api.md](../../001-admin-auth/contracts/api.md) の約束をそのまま使う。ブラウザからは同一オリジンの `/api/*` を呼び、本文は JSON、エラーは `{ "error": { "code": "..." } }` の形で返す。表示する文言は frontend が持つ。権限の表記(公開、ログイン、所属、オーナー、端末)も 001 と同じ。

005 では、権限に次の1つを足す。

| 表記 | 条件 | 満たさない場合 |
|---|---|---|
| 利用者 | 有効な端末の Cookie があり、その端末が利用者に結びついている | 401 `device_not_found` |

端末が有効期間を過ぎた、または利用者の登録が解除された場合も 401 `device_not_found` を返す。画面はこれを受けて 001 の入口の案内を出す(spec の Edge Cases)。

005 で使うエラーコード:

| コード | ステータス | 意味 |
|---|---|---|
| `questions_changed` | 409 | 質問を保存しようとしたが、読み込んだ後で他の管理者が質問を変えていた(research R5) |
| `already_done` | 409 | 要望はすでに対応済み |
| `already_open` | 409 | 要望はすでに未対応 |
| `already_confirmed` | 409 | 記録はすでに確認済み |
| `already_unconfirmed` | 409 | 記録はすでに未確認 |

## 利用者の端末から

| メソッドとパス | 権限 | 本文 | 成功 |
|---|---|---|---|
| GET `/api/device/home` | 利用者 | なし | 200 下記 |
| GET `/api/device/health-questions` | 利用者 | なし | 200 下記 |
| POST `/api/device/health-checks` | 利用者 | 下記 | 201(保存済みの再送なら 200) |
| POST `/api/device/wishes` | 利用者 | 下記 | 201(保存済みの再送なら 200) |

**GET `/home`**(利用者画面の表示に使う。FR-005、FR-027)

```json
{
  "checked_today": true,
  "wishes": [
    { "id": "…", "category": "drink", "note": "お茶がいいです", "status": "open", "created_at": "2026-12-10T01:23:45Z" }
  ]
}
```

`wishes` は、この利用者が24時間以内に送った要望を新しい順に返す。対応した管理者の名前は返さない。

**GET `/health-questions`**(答える前に、グループの今の質問を取る)

```json
{
  "question_set_id": "…",
  "questions": [
    { "text": "体の調子", "choices": ["げんき", "ふつう", "つらい"] }
  ]
}
```

どの答えがマイナスかは返さない(research R3)。

**POST `/health-checks`** の本文と応答

```json
{
  "submission_id": "…(画面が入力を始めるときに作る UUID)",
  "question_set_id": "…",
  "answers": [2, 1, 0],
  "note": "きのうは孫が来ました"
}
```

- `answers` は、各質問で選んだ答えの番号(0から)。質問の順に、質問の数と同じだけ送る。
- `note` は省略、`null`、空の文字列のどれでも「書かなかった」として扱う。200文字を超えれば 422 `validation_error`。
- 応答は `{ "id": "…", "has_negative": true }`。画面は `has_negative` が true のときに「職員さんにお知らせしました」を出す(FR-006)。
- `question_set_id` が利用者のグループの版でない、または `answers` の数や番号が合わない場合は 422 `validation_error`。

**POST `/wishes`** の本文と応答

```json
{ "submission_id": "…", "category": "drink", "note": "お茶がいいです" }
```

- `category` は `talk`、`drink`、`room_temp`、`health`、`other` のどれか。
- `note` は省略してよい。100文字を超えれば 422 `validation_error`(FR-026)。
- 応答は `{ "id": "…" }`。

**同じ送信が重ねて届いた場合**(FR-019): 同じ利用者の同じ `submission_id` が届いたら、新しく保存せず、先に保存したものを 200 で返す。本文が最初の送信と違っても、最初の内容を返す。

## 管理画面から:毎日の質問

| メソッドとパス | 権限 | 本文 | 成功 | 主なエラー |
|---|---|---|---|---|
| GET `/api/groups/{id}/health-questions` | 所属 | なし | 200 下記 | |
| PUT `/api/groups/{id}/health-questions` | 所属 | 下記 | 200(GET と同じ形) | 409 `questions_changed`、422 `validation_error` |

利用者に関わる操作なので、メンバーも変更できる(001 の FR-041、spec の FR-029)。

```json
{
  "version": 3,
  "questions": [
    {
      "text": "体の調子",
      "choices": [
        { "text": "げんき", "negative": false },
        { "text": "ふつう", "negative": false },
        { "text": "つらい", "negative": true }
      ]
    }
  ]
}
```

PUT の本文は `{ "base_version": 3, "questions": [...] }`。検証のルールは [data-model.md](../data-model.md) の `health_question_sets` を参照。`base_version` が今の版と違えば、何も変えずに 409 `questions_changed` を返す(research R5)。

## 管理画面から:体調の記録

| メソッドとパス | 権限 | 本文 | 成功 | 主なエラー |
|---|---|---|---|---|
| GET `/api/groups/{id}/health-checks` | 所属 | なし | 200 下記 | 404 `not_found`(`resident_id` がこのグループの利用者でない) |
| POST `/api/groups/{id}/health-checks/{checkId}/confirm` | 所属 | なし | 200 記録1件 | 404 `not_found`、409 `already_confirmed` |
| POST `/api/groups/{id}/health-checks/{checkId}/unconfirm` | 所属 | なし | 200 記録1件 | 404 `not_found`、409 `already_unconfirmed` |

**GET の問い合わせの項目**

| 項目 | 値 | 既定 |
|---|---|---|
| `filter` | `all`、`unconfirmed`、`negative`、`negative_unconfirmed`、`negative_confirmed`(FR-028) | `all` |
| `resident_id` | 利用者の ID。指定すると、その利用者の記録だけを返す(FR-013) | なし |
| `offset` | 0以上 | 0 |
| `limit` | 1〜100 | 50 |

並びは `created_at` の新しい順、同じ時刻なら `id` の順(research R8)。

```json
{
  "items": [
    {
      "id": "…",
      "resident": { "id": "…", "name": "山田" },
      "created_at": "2026-12-10T01:23:45Z",
      "answers": [{ "question": "体の調子", "answer": "つらい", "negative": true }],
      "has_negative": true,
      "note": "腰が痛いです",
      "confirmed_by": null,
      "confirmed_at": null
    }
  ],
  "has_more": false
}
```

`confirmed_by` は確認済みのとき `{ "id": "…", "name": "佐藤" }`、未確認なら `null`。

他のグループの記録の ID と存在しない ID は、どちらも 404 `not_found` にする(001 の FR-031)。

## 管理画面から:要望

| メソッドとパス | 権限 | 本文 | 成功 | 主なエラー |
|---|---|---|---|---|
| GET `/api/groups/{id}/wishes` | 所属 | なし | 200 下記 | |
| POST `/api/groups/{id}/wishes/{wishId}/done` | 所属 | なし | 200 要望1件 | 404 `not_found`、409 `already_done` |
| POST `/api/groups/{id}/wishes/{wishId}/reopen` | 所属 | なし | 200 要望1件 | 404 `not_found`、409 `already_open` |

**GET の問い合わせの項目**: `status` は `open` または `done`(必須)。`offset` と `limit` は体調の記録と同じ。並びは、`open` は古い順、`done` は対応した日時の新しい順(FR-012)。

```json
{
  "items": [
    {
      "id": "…",
      "resident": { "id": "…", "name": "山田" },
      "category": "drink",
      "note": "お茶がいいです",
      "status": "done",
      "created_at": "2026-12-10T01:23:45Z",
      "done_by": { "id": "…", "name": "佐藤" },
      "done_at": "2026-12-10T01:30:00Z"
    }
  ],
  "has_more": false
}
```

## 既存の API の変更

| メソッドとパス | 変更 |
|---|---|
| GET `/api/groups/{id}/residents` | 各利用者に `checked_today`(真偽値)を足す(FR-016) |
| GET `/api/groups/{id}/notifications` | 下記の3つの項目を足す(FR-015) |
| DELETE `/api/groups/{id}/residents/{residentId}` | その利用者の記録と要望も削除する(FR-022) |
| POST `/api/groups` | 既定の質問の版1も作る |

通知の例:

```json
{
  "pending_join_requests": 0,
  "pending_name_requests": 0,
  "disabled_entries": [],
  "open_wishes": 2,
  "unconfirmed_health_checks": 5,
  "unconfirmed_negative_health_checks": 1
}
```

3つの項目は、オーナーとメンバーのどちらにも実数を返す。
