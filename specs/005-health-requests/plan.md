# Implementation Plan: 体調記録・要望フォーム

**Branch**: `005-health-requests` | **Date**: 2026-12-10 | **Spec**: [spec.md](./spec.md)

**Input**: Feature specification from `specs/005-health-requests/spec.md`

## Summary

利用者が、グループの毎日の質問(1〜5問、ボタンで答える)と任意の自由記入で体調を記録し、決まった項目と任意の短い文で職員に要望を送れるようにする。どちらも AI を通さない(憲法 III)。管理者は、届いたすべての記録と要望を通知で知り、記録を確認済みにし、要望を対応済みにする。全員の記録の画面では、マイナスの答えや未確認の記録に絞り込める。毎日の質問はグループごとに管理者が作り変えられる。

001 の構成(Next.js → `/api/*` → FastAPI → MySQL、Cookie による管理者と端末の識別、`deps.py` に集めた権限の判定、通知の導出)をそのまま使い、テーブル3つと API、画面を足す。質問は版ごとに JSON で保存し、記録には送った時点の質問と答えを写す(research R2、R3)。設計の根拠は [research.md](./research.md) に記録する。

## Technical Context

**Language/Version**: Python 3.13 / TypeScript 5.9(Node.js 22)。001 と同じ

**Primary Dependencies**: 001 と同じ(FastAPI、SQLAlchemy 2.1、Alembic、PyMySQL、Next.js 16、React 19)。新しいパッケージは追加しない

**Storage**: MySQL 8.4。テーブル `health_question_sets`、`health_checks`、`wishes` を追加する(マイグレーション `0002`)。質問と記録の答えは JSON 列に持つ

**Testing**: backend は pytest + TestClient(実 MySQL)、frontend は Playwright。001 と同じ。範囲は下の「テスト方針」を参照

**Target Platform**: docker compose で動く Linux コンテナと、タブレットやスマホのモダンブラウザ。001 と同じ

**Project Type**: Web アプリケーション(モノレポ)

**Performance Goals**: 送信から管理画面の通知まで10秒以内(開き直したとき。SC-003)、対応済みから利用者画面の表示まで10秒以内(開き直したとき。SC-008)。どちらも通知と状態を毎回数え直すだけなので、規模の範囲で満たせる

**Constraints**: 記録と要望は端末と kikumimi のサーバーの外に出さない(FR-021、憲法 II)。外部サービスを使わない。日付の区切りは日本時間(UTC+9 固定。research R6)

**Scale/Scope**: グループあたり利用者数十人。全員の記録を通知するので記録は1日に数十〜百件程度増えうる。一覧は50件ずつ表示する(research R8)。画面は利用者向け3(1つは変更)、管理者向け5(1つは変更)

**利用者画面の基準**: 001 の plan で決めた値(本文24px以上、ボタンの高さ64px以上、1画面の主な操作は1つ)。`/home` は2つの入口を並べるメニューとする(research R10)

## テスト方針

spec の受け入れシナリオ、エッジケース、SC を自動試験で網羅する。権限、状態、同時操作、データの残り方は backend で、画面と利用者の流れは frontend で確かめる。001 の方針(試験ごとに全テーブルを空にする、時刻を差し替える、権限の網羅の表)をそのまま使う。

### backend(pytest + TestClient)

| ファイル | 主な確認内容 | 対応 |
|---|---|---|
| `test_health_questions.py`(新規) | 既定の3問(新しいグループと、マイグレーションの後の既存のグループ)、質問と答えの数と文字数の検証、答えの重複、マイナスの答えなしの質問、版の追加、`base_version` の食い違い、他のグループの質問に影響しないこと | US5、FR-002、FR-029、FR-030、FR-032 |
| `test_health_checks.py`(新規) | 記録の保存、答えの数と番号の検証、他のグループの版の拒否、古い版での保存、質問と答えの写し、`has_negative`、自由記入の正規化と200文字、全記録が未確認で保存、確認済みと未確認に戻す、`checked_today` と日付の境目(日本時間の0時の直前と直後)、一覧の絞り込み5種、利用者ごとの一覧、並び順、50件の区切り、質問を変えた後の過去の記録の表示 | US1、US4、FR-001〜006、FR-013、FR-014、FR-016、FR-028、FR-031、FR-033 |
| `test_wishes.py`(新規) | 要望の保存、項目の検証、短い文の正規化と100文字、未対応と対応済みの一覧と並び順、対応済みにする・戻す(管理者と日時)、利用者画面の24時間以内の要望と状態、同じ要望の連続はそれぞれ保存 | US2、US3、FR-007〜012、FR-026、FR-027 |
| `test_permissions.py`(追加) | 005 の全 API を6つの立場で確かめる。権限「利用者」の行(端末は登録済みのものを使う)を表に足す | FR-023〜025、SC-004 |
| `test_notifications.py`(追加) | 3つの項目の数え方、確認済みや対応済みで減ること、オーナーとメンバーで同じ値 | FR-015、SC-003 |
| `test_resident_removal.py`(追加) | 登録解除で記録と要望が消え、通知の数からも消えること | FR-022 |
| `test_concurrency.py`(追加) | 同じ要望の同時の対応済み、同じ記録の同時の確認済み、同じ版からの同時の質問の保存、同じ `submission_id` の同時の送信 | FR-011、FR-014、FR-019、SC-005、SC-006 |
| `test_device_access.py`(新規) | 有効期間を過ぎた端末、登録を解除された利用者の端末、未登録の端末からの送信が 401 `device_not_found` で、何も保存されないこと | FR-023、spec の Edge Cases |

### frontend(Playwright)

| ファイル | 主な確認内容 | 対応 |
|---|---|---|
| `health-check.spec.ts`(新規) | 1画面に1問、「もどる」で前の答えが選ばれていること、「やめる」で保存されないこと、自由記入あり・なしの送信、マイナスの答えのお知らせ、今日の記録の表示、送信の失敗で答えと文が残ること、送信中のボタンの無効化、操作の回数 | US1、SC-001、FR-018 |
| `wish.spec.ts`(新規) | 項目の表示、確かめる画面、短い文あり・なし、「やめる」、`/home` の状態の表示(届いています/対応しました)、操作の回数 | US2、SC-002、FR-027 |
| `health-admin.spec.ts`(新規) | 通知とリンク、全員の記録の画面の絞り込み(URL に残ること)、確認済みと未確認に戻す、利用者一覧の「きょうの体調」と利用者ごとの記録、409 の表示 | US4、FR-013〜016、FR-028 |
| `wish-admin.spec.ts`(新規) | 未対応と対応済みの一覧、対応済みにする・戻す、利用者画面への反映 | US3、SC-008 |
| `health-questions.spec.ts`(新規) | 質問の追加、削除、並べ替え、マイナスの答えの設定、上限と下限の表示、保存後に利用者画面で新しい質問が出ること、`questions_changed` で入力が残ること | US5 |
| `resident-a11y.spec.ts`(追加) | `/home`、`/health`、`/wish` の文字とボタンの実寸、タブレットの画面幅 | FR-017 |
| `isolation.spec.ts`(追加) | 他のグループの記録、要望、質問の画面が404になること | FR-024、SC-004 |
| `demo.spec.ts`(追加) | 展示デモの通しに、体調の記録、要望の送信、通知の確認、要望を対応済みにする操作を足す(`--repeat-each=5`) | SC-007 |

- 二重の送信、同時操作、日付の境目は backend で確かめ、Playwright では扱わない(001 と同じ方針)。
- 送信の失敗は、Playwright で API への通信を一度だけ止めて再現する。

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| 憲法の項目 | 判定 | 根拠 |
|---|---|---|
| I. 安全で優しい応答 | 合格 | AI の応答はない。利用者向けの文言は否定も催促もしない(screens.md)。マイナスの答えは職員に通知し、急ぐときは職員を呼ぶよう案内する。会話の緊急アラート(002)とは別に扱う(spec の Assumptions) |
| II. プライバシーとローカル処理 | 合格 | 記録と要望は端末と kikumimi のサーバー(MySQL)だけに保存し、外部サービスに送らない(FR-021)。通知も管理画面への表示のみ |
| III. AI の役割の限定 | 合格 | 体調の記録と要望は専用のフォームで受け付け、AI を通さない(FR-020)。自由記入と短い文も、AI で要約や分類をしない |
| IV. アクセシビリティ | **逸脱を記録** | 本機能の入力はボタンとテキストのみで、音声で答えられない。下の Complexity Tracking を参照。文字とボタンの大きさと操作数は 001 の基準に従う |
| 技術スタック | 合格 | モノレポ、Next.js、FastAPI、MySQL を使い、新しいサービスやパッケージを足さない。GPU を使わない |
| 開発プロセス | 合格 | 1機能 = 1spec = 1ブランチ = 1 worktree、Conventional Commits。範囲は spec の clarify で決めた内容に限る。質問を正規化したテーブルや通知の配信など、要件にない作り込みはしない(research R2、R7) |
| 認証の範囲 | 合格 | 利用者は 001 の端末の Cookie で識別し、新しい認証を課さない。管理者の操作は 001 のログインと所属の確認を使う |

**Phase 1 後の再確認**: 合格(逸脱は上記の1件のみ)。設計で新しく増えた外部との通信はない。利用者の端末に、どの答えがマイナスかを返さない形にしたので(research R3)、端末の送信内容を変えて通知を逃れることもできない。

## Project Structure

### Documentation (this feature)

```text
specs/005-health-requests/
├── plan.md
├── research.md
├── data-model.md
├── quickstart.md
├── contracts/
│   ├── api.md
│   └── screens.md
└── tasks.md             # /speckit-tasks で作成
```

### Source Code (repository root)

001 の構成に、次のファイルを足す(「変更」と書いたものは既存のファイル)。

```text
backend/
├── alembic/versions/
│   └── 0002_health_and_wishes.py   # 3つのテーブルと、既存のグループの既定の質問
├── app/
│   ├── models.py                   # 変更: HealthQuestionSet、HealthCheck、Wish
│   ├── schemas.py                  # 変更: 005 の入出力、ResidentOut と NotificationsOut の項目。質問、答え、自由記入、短い文の検証は、001 の名前の検証(_short_name)と同じく NFC と前後の空白の除去をしてから数える
│   ├── errors.py                   # 変更: 005 のエラーコード
│   ├── deps.py                     # 変更: 端末に結びついた利用者を返す依存(権限「利用者」)
│   ├── jst.py                      # 新規: 日本時間の今日の0時を UTC で返す
│   ├── routers/
│   │   ├── device_forms.py         # 新規: /api/device/home、health-questions、health-checks、wishes
│   │   ├── health.py               # 新規: /api/groups/{id}/health-questions、health-checks
│   │   ├── wishes.py               # 新規: /api/groups/{id}/wishes
│   │   └── groups.py               # 変更: residents に checked_today
│   └── services/
│       ├── health_questions.py     # 新規: 既定の質問、検証、版の追加
│       ├── health_checks.py        # 新規: 保存、一覧、確認
│       ├── wishes.py               # 新規: 保存、一覧、対応
│       ├── memberships.py          # 変更: グループの作成で既定の質問を作る
│       └── requests.py             # 変更: 通知の3項目、登録解除で記録と要望を削除
└── tests/                          # テスト方針の表のとおり

frontend/
├── src/
│   ├── app/
│   │   ├── (resident)/
│   │   │   ├── home/page.tsx                   # 変更: 入口のボタン、今日の記録、要望の状態
│   │   │   ├── health/page.tsx                 # 新規
│   │   │   └── wish/page.tsx                   # 新規
│   │   └── admin/groups/[id]/
│   │       ├── page.tsx                        # 変更: きょうの体調の列
│   │       ├── health/page.tsx                 # 新規: 全員の記録
│   │       ├── residents/[residentId]/health/page.tsx  # 新規: 利用者ごとの記録
│   │       ├── wishes/page.tsx                 # 新規
│   │       └── health-questions/page.tsx       # 新規
│   ├── components/
│   │   ├── HealthCheckForm.tsx         # 新規: 質問を1つずつ、自由記入、送信
│   │   ├── WishForm.tsx                # 新規: 項目、確かめる画面、送信
│   │   ├── CountedTextarea.tsx         # 新規: 残りの文字数を出す入力欄(自由記入と短い文で共有)
│   │   ├── HealthCheckList.tsx         # 新規: 記録の行、絞り込み、さらに表示、確認の操作
│   │   ├── WishList.tsx                # 新規: 要望の行と対応の操作
│   │   ├── HealthQuestionsEditor.tsx   # 新規
│   │   ├── NotificationBanner.tsx      # 変更: 3つの項目
│   │   └── GroupNav.tsx                # 変更: メニューの3項目
│   └── lib/
│       ├── types.ts                    # 変更
│       ├── messages.ts                 # 変更: 005 の文言と要望の項目の言葉
│       └── text.ts                     # 変更: backend と同じ文字数の数え方
└── e2e/                                # テスト方針の表のとおり
```

**Structure Decision**: 001 と同じモノレポ構成とする。権限の判定は `backend/app/deps.py` に集め、利用者の端末からの API は「端末に結びついた利用者」の依存を通す。管理画面の API は 001 の「所属」の依存をそのまま使い、パスのグループの中でだけ記録と要望を探す(FR-024、FR-025)。001 の `routers/requests.py`(申請)と取り違えないよう、要望は `wishes` と呼ぶ(research R1)。

## Complexity Tracking

| Violation | Why Needed | Simpler Alternative Rejected Because |
|-----------|------------|-------------------------------------|
| 憲法 IV「音声入出力を主」に対し、本機能の入力はボタンとテキストのみ | 音声認識は音声入力の機能(003)で作る。体調の質問はボタンで答えられるので、文字を打てない利用者も使える。自由記入と短い文は任意で、書かなくても送れる | 本機能で音声入力を作ると、003 の音声認識の基盤を先に作ることになり、範囲外の作り込みになる。音声で答える機能は 003 の後に検討する(spec の Assumptions) |
