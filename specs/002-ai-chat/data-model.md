# Data Model: AIチャット(テキスト)

001 の [data-model.md](../001-admin-auth/data-model.md) の決まり(`utf8mb4`、ID は UUIDv4 の `CHAR(36)`、日時は UTC)に従う。001 のテーブルは変えず、次の4つを足す。マイグレーションは `0002_chat.py`。

## テーブル

### conversations(会話)

| 列 | 型 | 制約・ルール |
|---|---|---|
| id | CHAR(36) | PK |
| resident_id | CHAR(36) | FK → residents |
| open_resident_id | CHAR(36) | NULL 可、UNIQUE。終わっていない間は `resident_id` と同じ値、終えたら NULL。MySQL には条件付きの UNIQUE がないので、この列で「利用者ごとに終わっていない会話は1つ」(FR-007)を構造で保証する |
| started_at | DATETIME | |
| last_activity_at | DATETIME | 最後にメッセージを保存した時刻。無操作の判定に使う(C8) |
| ended_at | DATETIME | NULL 可。終わっていない間は NULL |
| end_reason | ENUM('resident','idle') | NULL 可。`resident` は「おわる」、`idle` は無操作の10分 |
| generating_since | DATETIME | NULL 可。返事を作っている間だけ値を持つ。1台1要求の判定に使う(C6) |

### conversation_messages(メッセージ)

| 列 | 型 | 制約・ルール |
|---|---|---|
| id | CHAR(36) | PK |
| conversation_id | CHAR(36) | FK → conversations |
| seq | INT | 会話の中の順番(1から)。UNIQUE(conversation_id, seq)。日時は秒までなので、同じ秒の利用者のメッセージと返事の順を決めるために持つ |
| role | ENUM('resident','ai') | 送り手 |
| kind | ENUM('message','greeting','farewell') | `greeting` と `farewell` は決まった文(C9)。往復数と履歴(C7)は `message` だけで数える |
| content | VARCHAR(1000) | 利用者のメッセージは NFC に正規化し、前後の空白を除いて1〜200文字(FR-004)。AI の返事の上限は `num_predict` で決まり、1000文字に収まる |
| interrupted | BOOLEAN | 既定 false。推論が途中で失敗し、返事が途中までのときに true |
| created_at | DATETIME | |

利用者のメッセージと AI の返事は、返事を作り終えたとき(または途中で失敗したとき)に、同じトランザクションで保存する。推論が1文字も返さずに失敗した場合は、どちらも保存しない(FR-022 で、送ったメッセージを入力欄に戻すため)。

### urgent_alerts(緊急アラート)

| 列 | 型 | 制約・ルール |
|---|---|---|
| id | CHAR(36) | PK |
| resident_id | CHAR(36) | FK → residents |
| conversation_id | CHAR(36) | FK → conversations、UNIQUE。1つの会話につき最大1件(FR-017) |
| created_at | DATETIME | 最初の緊急の発言を記録した時刻 |
| updated_at | DATETIME | 最後に発言を加えた時刻。004 で新しい順に並べるため |
| acknowledged_at | DATETIME | NULL 可。本機能では常に NULL で記録する(FR-018)。確認の操作は 004 で作る |

グループは `resident_id` からたどる。004 で管理者に表示するときも、001 の所属の確認と同じく利用者のグループで絞る。

### urgent_alert_utterances(アラートの該当の発言)

| 列 | 型 | 制約・ルール |
|---|---|---|
| id | CHAR(36) | PK |
| alert_id | CHAR(36) | FK → urgent_alerts |
| request_id | CHAR(36) | UNIQUE。送信の要求ごとに backend が作る ID。キーワードと `urgent` の両方で見つけたときに、同じ発言を2行にしないため |
| content | VARCHAR(200) | 該当の発言。メッセージの行とは結びつけずに写しを持つ。推論が失敗してメッセージが保存されなくても、アラートは残すため |
| said_at | DATETIME | 発言を受け取った時刻 |
| detected_by | ENUM('keyword','llm','both') | どちらの方法で見つけたか(C2)。評価で方法ごとの Recall を出すため |

## 状態の遷移

### 会話

```text
(なし) --開始--> 会話中 --「おわる」--> 終了(resident)
                  │
                  └--最後のメッセージから10分(返事を作っている間は除く)--> 終了(idle)
```

- 開始のときに、利用者に終わっていない会話があれば、新しく作らずにそれを返す。無操作で終えるべき会話なら、先に終えてから新しく作る
- 会話中の間は、`generating_since` が NULL(待機)と値あり(返事を作っている)を行き来する
- 終了した会話は変更しない。利用者からは見えなくなり(FR-025)、管理者からは見える(FR-026)

### 送信の処理

1. 端末の確認(001 の `current_device` と、利用者に結びついていること)
2. 本文の検証(1〜200文字)
3. 終わっていない会話の取得。なければ 409 `no_conversation`。無操作で終えるべきなら終えて 409 `no_conversation`
4. `generating_since` の取得(C6)。取れなければ 409 `reply_in_progress`
5. ここから生成スレッド(C4): キーワードの照合とアラートの記録 → 枠の確保(C5) → Ollama の呼び出しと `urgent` によるアラートの記録 → メッセージの保存と `last_activity_at` の更新 → `generating_since` の解除

### 緊急アラート

- 会話の中で最初に緊急の発言を見つけたら、アラートと発言を作る
- 同じ会話で次の発言を見つけたら、発言を加えて `updated_at` を更新する
- 同じ発言をキーワードと `urgent` の両方で見つけたら、`detected_by` を `both` にする

## 削除

001 の利用者の登録解除(FR-047、`services/requests.py` の `remove_resident`)で、本機能のデータも同じトランザクションで消す(FR-027)。外部キーの順に、`urgent_alert_utterances`、`urgent_alerts`、`conversation_messages`、`conversations` を消してから、`residents` を消す。

登録解除の時点で返事を作っている途中だった場合、生成スレッドの保存は、会話の行がないので何もせずに終わる(保存の前に会話の行をロックして確かめる)。
