# API Contract: AIチャット(テキスト)

001 の [contracts/api.md](../../001-admin-auth/contracts/api.md) の決まり(同一オリジンの `/api/*`、JSON の本文、エラーの形、権限の表記)に従う。権限の表記に次を足す。

| 表記 | 条件 | 満たさない場合 |
|---|---|---|
| 利用者 | 「端末」かつ、端末が利用者に結びついている | 401 `device_not_found` |

「利用者」の権限は、利用者に結びついていない端末(確認待ち、却下、未登録)を、Cookie のない端末と同じ応答にする。画面は 001 の端末の状態で振り分け直す。

## 利用者の会話

| メソッドとパス | 権限 | 本文 | 成功 | 主なエラー |
|---|---|---|---|---|
| GET `/api/chat/conversation` | 利用者 | なし | 200 `{conversation: 会話 \| null}` | |
| POST `/api/chat/conversation` | 利用者 | なし | 201 `{conversation: 会話}`(終わっていない会話があれば 200 でそれを返す) | |
| POST `/api/chat/conversation/messages` | 利用者 | `content` | 200 NDJSON のストリーム(下記) | 409 `no_conversation`、409 `reply_in_progress`、422 `validation_error` |
| POST `/api/chat/conversation/end` | 利用者 | なし | 200 `{farewell: メッセージ}` | 409 `no_conversation`、409 `reply_in_progress` |

GET は、無操作で終えるべき会話を終えてから返す(C8)。終わった会話は返さない(FR-025)。

「会話」の形:

```json
{
  "id": "…",
  "started_at": "2026-12-02T01:23:45Z",
  "generating": false,
  "messages": [
    { "role": "ai", "kind": "greeting", "content": "たろうさん、こんにちは。…", "interrupted": false, "created_at": "…" },
    { "role": "resident", "kind": "message", "content": "今日は寒いね", "interrupted": false, "created_at": "…" }
  ]
}
```

`generating` が true の間は、返事を作っている途中で、送信と「おわる」は 409 `reply_in_progress` になる。再読み込みした画面はこの間、2秒ごとに GET で取り直す(C4)。

`content` は NFC に正規化し、前後の空白(全角を含む)を除いて1〜200文字。満たさない場合は 422 `validation_error`。

### 送信の応答(NDJSON)

409 と 422 は、ストリームを始める前に通常の JSON のエラーで返す。ストリームを始めた後のエラーは、イベントで返す(HTTP の状態は 200 のまま)。応答には `Cache-Control: no-cache, no-transform` と `X-Accel-Buffering: no` を付ける(C3)。

| イベント | 形 | 意味 |
|---|---|---|
| `accepted` | `{"type":"accepted"}` | 受け付けた。最初に必ず送る |
| `waiting` | `{"type":"waiting"}` | 推論の枠が空いていないので待っている(FR-021)。枠が取れたら `delta` が続く |
| `delta` | `{"type":"delta","text":"…"}` | 返事の続き。届いた順につなげて表示する |
| `done` | `{"type":"done"}` | 返事が終わり、利用者のメッセージと返事を保存した |
| `error` | `{"type":"error","code":"…","partial":bool}` | 返事を作れなかった。`partial` が true なら、ここまでの返事は保存した |

`error` の `code`:

| code | 状況 | 画面の対応 |
|---|---|---|
| `busy` | 30秒待っても枠が空かない | 時間をおいて話しかけるよう案内し、送ったメッセージを入力欄に戻す |
| `llm_unavailable` | 推論用の PC につながらない、または時間切れ | 同上。`partial` が true なら、ここまでの返事を残して続きを送れなかったことを案内する |
| `conversation_gone` | 返事を作っている間に、利用者の登録が解除された | 端末の状態を取り直して振り分ける |

緊急の発言の判定とアラートは 004 で加える。004 でも、アラートは利用者の画面には出さない(spec の Clarifications)ので、このストリームのイベントは増やさない見込みである。

## 管理者の会話の閲覧

| メソッドとパス | 権限 | 本文 | 成功 |
|---|---|---|---|
| GET `/api/groups/{id}/residents/{residentId}/conversations` | 所属 | なし | 200 `{resident: {id, name}, conversations: [会話の概要]}` |
| GET `/api/groups/{id}/residents/{residentId}/conversations/{conversationId}` | 所属 | なし | 200 会話の詳細 |

他のグループの利用者、存在しない利用者、その利用者のものではない会話は、すべて 404 `not_found` にする(FR-029、001 の R8)。どちらも無操作で終えるべき会話を終えてから返す。

「会話の概要」(新しい順):

```json
{ "id": "…", "started_at": "…", "ended_at": null, "end_reason": null, "turns": 3 }
```

`ended_at` が null なら会話中。`turns` は利用者の `kind: message` の数。

「会話の詳細」:

```json
{
  "id": "…", "resident": {"id": "…", "name": "たろう"},
  "started_at": "…", "ended_at": "…", "end_reason": "resident", "generating": false,
  "messages": [ { "role": "ai", "kind": "greeting", "content": "…", "interrupted": false, "created_at": "…" } ]
}
```

## 001 の API の変更

| API | 変更 |
|---|---|
| DELETE `/api/groups/{id}/residents/{residentId}` | 会話とメッセージも消す(FR-027)。応答は変えない |

## エラーコードの追加

| code | 状態 | 意味 |
|---|---|---|
| `no_conversation` | 409 | 終わっていない会話がない(無操作で終わった場合を含む) |
| `reply_in_progress` | 409 | この端末の返事を作っている途中(FR-019) |
