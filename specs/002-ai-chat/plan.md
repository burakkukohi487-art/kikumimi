# Implementation Plan: AIチャット(テキスト)

**Branch**: `002-ai-chat` | **Date**: 2026-12-02 | **Spec**: [spec.md](./spec.md)

**Input**: Feature specification from `specs/002-ai-chat/spec.md`

## Summary

利用者が AI とテキストで会話する画面、安全な応答のシステムプロンプト、同時利用の制御、会話の記録と管理者による閲覧を実装する。kikumimi で初めて推論用の PC(ai-server の Ollama)を使う機能である。体調不良や緊急性のある発言の判定とアラートは作らない(spec の Clarifications により 004 で作る)。

backend は Ollama の `/api/chat` をストリーミングで呼び、返事を NDJSON でブラウザへ流す。返事の生成は画面の接続から切り離した生成スレッドで行い、画面が閉じても最後まで作って保存する。推論の枠は backend で3つと数え、超えた要求には待つよう案内する。設計の根拠は [research.md](./research.md) に記録する。

## Technical Context

**Language/Version**: Python 3.13 / TypeScript 5.9(Node.js 22)。001 と同じ

**Primary Dependencies**:

- backend: 001 の依存に加え、httpx 0.28 を本番の依存に移す(001 では試験用のみ)。Ollama の呼び出しに使う
- frontend: 追加なし。ストリームは `fetch` の `ReadableStream` で読む
- 推論用の PC: Ollama(Vulkan)、`qwen3:8b`

**Storage**: MySQL 8.4。テーブルを2つ足す([data-model.md](./data-model.md))

**Testing**: 001 と同じ(pytest + 実 MySQL、Playwright)。推論は fake に差し替える(C11)。応答の質と速さは、実際の推論に対する評価スクリプトで測る(C12)

**Target Platform**: docker compose で動くノートPCのコンテナ、LAN で直結した推論用の PC、来場者のスマホとタブレットのブラウザ

**Project Type**: Web アプリケーション(モノレポ)

**Performance Goals**: 同時推論数は3。3人が同時に送ったとき、表示の開始が平均3秒以内・最長8秒以内(SC-001)、95% が15秒以内に表示し終わる(SC-002)

**Constraints**: 会話は施設や会場の LAN の外に出さない(憲法 II)。推論用の PC はノートPCとだけ直結し、来場者のスマホからは届かない(ai-server の ufw で 192.168.50.0/24 からの 11434 だけを許可)。backend は uvicorn の1プロセスで動かす(C5 のセマフォの前提)

**Scale/Scope**: 展示で同時に話す来場者が数人、施設で1グループ数十人。画面は利用者向け1(`/chat`)と `/home` の変更、管理者向け2

**利用者画面の基準**: 001 と同じ(本文24px以上、ボタンの高さ64px以上、1画面の主な操作は1つ)。会話の画面の主な操作は「おくる」とする

**応答の基準**(憲法 I が spec に委ねた値): spec の FR-010(2文以内、80文字以内)

## 推論用の PC

憲法の技術スタックの節は、推論用の PC で GPU を使うために Docker の外で動かす場合、理由と起動手順を plan に記録することを求めている。

**Docker の外で動かす理由**: 推論用の PC(GMKtec M6 Ultra、Ryzen 5 7640HS、Radeon 760M の内蔵 GPU、32GB)の GPU は ROCm に対応しておらず、Ollama の Vulkan で使う。Vulkan の内蔵 GPU をコンテナに渡す設定は不安定で、`OLLAMA_*` の環境変数で動作を確かめた実績があるのは、ホストに直接入れた Ollama である。また、推論用の PC はノートPCとは別の機器なので、ノートPCの docker compose には含められない。

**構成と起動の手順**(2026-11-29 に設定済み):

1. Ubuntu Server 26.04 に Ollama を公式のスクリプトで入れ、`mesa-vulkan-drivers` を入れて `ollama` ユーザーを `render` と `video` のグループに加える
2. `sudo systemctl edit ollama` で次の環境変数を設定する(override は2つの `###` のコメントの間に書く)
   - `OLLAMA_HOST=0.0.0.0`、`OLLAMA_NUM_PARALLEL=3`、`OLLAMA_KEEP_ALIVE=-1`、`OLLAMA_VULKAN=1`、`OLLAMA_IGPU_ENABLE=1`、`OLLAMA_CONTEXT_LENGTH=8192`
3. `ollama pull qwen3:8b`
4. ネットワーク: `eno1` を 192.168.50.10/24 に固定し、ノートPCのイーサネット(192.168.50.1/24)と直結する。ufw で 192.168.50.0/24 からの 11434 だけを許可する
5. 起動: 電源を入れると systemd が Ollama を起動する(BIOS で停電からの復帰時も自動で起動する)。確かめ方は [quickstart.md](./quickstart.md) の「実際の推論で動かす」

`OLLAMA_NUM_PARALLEL` と backend の `LLM_MAX_PARALLEL` は同じ値(3)にする。

## テスト方針

spec の受け入れシナリオ、エッジケース、SC を自動試験で網羅する。応答の内容の質(SC-003〜SC-005)と速さ(SC-001、SC-002)は、自動試験ではなく実際の推論に対する評価で測る。

### backend(pytest + TestClient、推論は fake)

| ファイル | 主な確認内容 | 対応 |
|---|---|---|
| `test_chat_conversation.py` | 開始とあいさつ、終わっていない会話の再利用、「おわる」とお別れ、無操作の10分(時刻の差し替え)、終わった会話が見えないこと | US1、FR-001、FR-005〜FR-008、FR-025 |
| `test_chat_messages.py` | 本文の検証、NDJSON のイベントの順、保存の内容と順番、履歴の12往復、推論の失敗(返事なし、途中まで)、登録解除との同時発生 | US1、FR-002〜FR-004、FR-022 |
| `test_chat_concurrency.py` | 1台1要求(同時の2要求、120秒の取り直し)、3つの枠と4つ目の `waiting`、30秒の `busy` | US3、FR-019〜FR-021、SC-008 |
| `test_prompts.py` | システムプロンプトに FR-009〜FR-012 の決まりが入っていること、利用者の名前を引用符で囲んで埋め込むこと、履歴の組み立て | US2、C10 |
| `test_llm_stream.py` | Ollama のストリームの読み取り(行の分割、`done`、途中で切れた場合)を、記録した応答で確かめる | C1、contracts/llm.md |
| `test_conversation_view.py` | 管理者の一覧と詳細、往復数、終わり方 | US4、FR-026 |
| `test_permissions.py`(001 を拡張) | 新しい API を権限の表に足す。利用者に結びついていない端末、他の利用者、他のグループ | FR-028〜FR-030、SC-007 |
| `test_resident_removal.py`(001 を拡張) | 登録解除で会話も消えること | FR-027 |

- 推論の fake は、DI で差し替える。待ち時間と失敗のしかたを試験ごとに指定できるようにする(C11)
- 生成スレッドの完了を待つ仕組みを試験用に持ち、時間に頼った待ち合わせをしない

### frontend(Playwright、compose の `LLM_BACKEND=fake`)

| ファイル | 主な確認内容 | 対応 |
|---|---|---|
| `chat.spec.ts` | 「おはなしする」、あいさつ、送信と少しずつの表示、送信中のボタン、おわる、再読み込みでの続き、200文字の上限、案内の表示 | US1、FR-008、FR-013 |
| `chat-errors.spec.ts` | 推論の失敗で入力欄に戻ること、`reply_in_progress`、`no_conversation`、登録解除後の振り分け | FR-021、FR-022、エッジケース |
| `chat-a11y.spec.ts` | 会話の画面の文字とボタンの実寸、スマホとタブレットの画面幅 | 憲法 IV、001 の基準 |
| `conversation-view.spec.ts` | 管理者の一覧と本文、他のグループの 404 | US4 |
| `chat-demo.spec.ts` | 展示デモの通し(`--repeat-each=5`) | SC-009 |

### 実際の推論での評価(`backend/evals/`)

[research.md](./research.md) の C12 と [quickstart.md](./quickstart.md) のとおり。結果は `docs/eval/002-ai-chat.md` に残す。

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| 憲法の項目 | 判定 | 根拠 |
|---|---|---|
| I. 安全で優しい応答(v3.0.0) | **逸脱を記録** | 否定・説教の禁止、診断・服薬・法律の判断の禁止、役割を守ることをシステムプロンプトで定める(contracts/llm.md、C10)。返事の長さの基準は spec の FR-010。評価で実測する(C12)。体調不良や緊急性のある発言のアラートと、様子を詳しく聞く話し方は 004 で作る。下の Complexity Tracking を参照 |
| II. プライバシーとローカル処理 | 合格 | 推論は LAN 内の推論用の PC の Ollama で行い、会話は端末、ノートPC、推論用の PC の外に出さない。推論用の PC は、施設や会場の LAN 内で kikumimi のために動かす機器にあたる |
| III. AIの役割の限定 | 合格 | AI は話し相手だけを行う。体調記録と要望は受け付けない(spec の Assumptions) |
| IV. アクセシビリティ | **逸脱を記録** | 本機能の入出力はテキストのみ。下の Complexity Tracking を参照。文字とボタンの大きさは 001 の基準に従う |
| 技術スタック | 合格 | ノートPCのサービスは docker compose のまま(サービスの追加なし)。LLM は Ollama。推論用の PC を Docker の外で動かす理由と起動手順は「推論用の PC」に記録した。同時推論数(3)と応答時間の基準は C5 で定めた。異変検知は 004 で行う |
| 開発プロセス | 合格 | 1機能 = 1spec = 1ブランチ。範囲外(音声、緊急の発言の判定とアラート、異変検知)は作らない |
| 認証の範囲 | 合格 | 利用者は 001 の端末の Cookie のみで会話し、認証を追加しない。管理者の閲覧は 001 の所属の確認を使う |

**Phase 1 後の再確認**: 合格。逸脱は I と IV の2件で、I は 004、IV は 001 と同じく 003 で解消する。

## Project Structure

### Documentation (this feature)

```text
specs/002-ai-chat/
├── plan.md
├── research.md
├── data-model.md
├── quickstart.md
├── contracts/
│   ├── api.md
│   ├── screens.md
│   └── llm.md
└── tasks.md             # /speckit-tasks で作成
```

### Source Code (repository root)

```text
compose.yaml             # backend に LLM_* と OLLAMA_*、CONVERSATION_IDLE_MINUTES を足す
env.example              # 同上の説明

backend/
├── alembic/versions/0002_chat.py
├── app/
│   ├── config.py        # llm_backend、ollama_base_url、ollama_model、llm_max_parallel など
│   ├── models.py        # Conversation、ConversationMessage
│   ├── schemas.py
│   ├── deps.py          # 利用者に結びついた端末(current_resident)
│   ├── chat/
│   │   ├── prompts.py   # システムプロンプト、決まった文(C10)
│   │   ├── llm.py       # ChatModel、Ollama の実装とストリームの読み取り、fake(C1、C11)
│   │   ├── slots.py     # 推論の枠(C5)
│   │   └── generation.py # 生成スレッド(C4)
│   ├── routers/
│   │   ├── chat.py      # 利用者の会話
│   │   └── conversations.py # 管理者の閲覧
│   └── services/
│       ├── conversations.py # 開始、終了、無操作の判定、履歴
│       └── requests.py  # remove_resident に会話の削除を足す
├── evals/               # 評価のデータとスクリプト(C12)
└── tests/

frontend/
├── src/
│   ├── app/
│   │   ├── (resident)/chat/page.tsx
│   │   ├── (resident)/home/page.tsx      # 「おはなしする」を足す
│   │   └── admin/groups/[id]/residents/[residentId]/
│   │       ├── page.tsx
│   │       └── conversations/[conversationId]/page.tsx
│   ├── components/      # ChatView、MessageList、ChatInput など
│   └── lib/
│       ├── chat-stream.ts # NDJSON の読み取り
│       └── messages.ts    # 文言を足す
└── e2e/

docs/eval/002-ai-chat.md  # 評価の結果
```

**Structure Decision**: 001 のモノレポの構成を引き継ぐ。推論に関わる処理は `backend/app/chat/` にまとめ、ルーターとサービスから分ける。プロンプトを1か所で確かめられるようにし(C10)、試験で推論を差し替えやすくするためである。

## Complexity Tracking

| Violation | Why Needed | Simpler Alternative Rejected Because |
|-----------|------------|-------------------------------------|
| 憲法 IV「音声入出力を主」に対し、会話の入出力はテキストのみ | 音声入力(STT と LAN 内の HTTPS)と読み上げ(VOICEVOX)は次の機能(003)で、本機能の会話の上に加える。会話の処理と安全性を先に固め、音声の遅延の計測をその上で行うためである | 本機能で音声まで作ると、HTTPS の準備、STT の選定、VOICEVOX の追加が重なり、1つの spec の範囲が大きくなりすぎる。テキストの会話は、音声の機能でも画面の土台と試験の手段として残る |
| 憲法 I「体調不良や緊急性のある発言、またはその疑いのある発言には管理者へアラートを出す」「様子を詳しく聞く」に対し、本機能では判定もアラートも作らない | 発言の3段階の判定、アラートの記録と管理者画面での表示、様子を詳しく聞く話し方は、異変検知の機能(004)でまとめて作る(spec の Clarifications)。判定の結果を返す出力の形と、管理者に見せる画面を一度に設計するためである | 本機能で記録だけを作ると、表示する画面がなく誰にも届かないアラートになり、004 で判定の形(3段階、感知した理由)を作り直すことになる。004 までの間は、利用者画面の「体のことは職員さんに」の案内(FR-013)と、管理者による会話の閲覧(FR-026)で補う |
