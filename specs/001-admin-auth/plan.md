# Implementation Plan: 管理者認証と所属管理

**Branch**: `001-admin-auth` | **Date**: 2026-11-06 | **Spec**: [spec.md](./spec.md)

**Input**: Feature specification from `specs/001-admin-auth/spec.md`

## Summary

管理者のメール・パスワード認証、管理グループと権限、招待コードと専用の入口、利用者の無認証の利用開始と端末の記憶、同名申請と参加申請の承認を実装する。kikumimi の最初の機能なので、モノレポと docker compose の土台もここで作る。

ブラウザは Next.js とだけ通信し、Next.js が `/api/*` を FastAPI へ転送する。管理者のログインと利用者の端末は、それぞれ HttpOnly Cookie とサーバー側の記録で識別する。設計の根拠は [research.md](./research.md) に記録する。

## Technical Context

**Language/Version**: Python 3.13 / TypeScript 5.9(Node.js 22)

**Primary Dependencies**:

- backend: FastAPI 0.162、SQLAlchemy 2.1(同期)、Alembic 1.20、PyMySQL 1.2、argon2-cffi 25.1、pydantic-settings
- frontend: Next.js 16.4(App Router・SSR)、React 19.3、qrcode 1.5

**Storage**: MySQL 8.4

**Testing**: backend は pytest + FastAPI TestClient(実 MySQL に接続)、frontend は Playwright。ほかに ruff、tsc、ESLint。範囲は下の「テスト方針」を参照

**Target Platform**: docker compose で動く Linux コンテナと、タブレット等のモダンブラウザ

**Project Type**: Web アプリケーション(モノレポ)

**Performance Goals**: 登録済み端末で5秒以内に利用者画面を表示(SC-003)。グループ1件あたり数十人の規模

**Constraints**: 外部サービスに依存しない(QR 生成も端末内)。本機能はGPUを使わない。展示会の LAN 内の HTTP でも動く。展示会と実機の確認では、会場の Wi-Fi やルーターを使わず、ノートPCのモバイルホットスポットを LAN にする(`scripts/exhibit-hotspot.ps1`)。インターネットのない会場でも来場者のスマホをつなげ、会話データを施設や会場の外へ出さないため(憲法II)

**Scale/Scope**: 小規模施設と展示デモ。画面は利用者向け4、管理者向け9

**利用者画面の基準**(憲法IVが spec に委ねた具体値を、plan で確定する): 本文24px以上、ボタンの高さ64px以上、1画面の主な操作は1つ

## テスト方針

spec の受け入れシナリオ、エッジケース、SC を自動試験で網羅する。権限と状態の正しさは backend で、画面と利用者の流れは frontend で確かめる。

### backend(pytest + TestClient)

| ファイル | 主な確認内容 | 対応 |
|---|---|---|
| `test_auth.py` | 登録の検証(管理者の名前を含む)、ログイン失敗の文言の統一、ログアウト後の無効化、7日の期限、ハッシュ保存、利用中の端末での拒否 | US1、FR-001〜006、FR-043、FR-044 |
| `test_schema.py` | モデルとマイグレーションの一致、エラーの形の統一 | 全体 |
| `test_groups.py` | 作成とオーナー化、複数所属、利用者一覧 | US1、US3、FR-007、FR-008 |
| `test_permissions.py` | 全 API を「未ログイン、非所属、申請中、メンバー、オーナー、端末のみ」の権限で網羅 | FR-031〜033、FR-041、SC-004、SC-005、SC-011 |
| `test_entries.py` | コードの形式と重複、再発行、無効化、30分の期限と期限後の表示、種別の取り違え、5回の入力ミス、回数のリセット | US4、FR-009〜016、FR-035、FR-036、FR-042、FR-048、SC-006、SC-009 |
| `test_join_requests.py` | 申請、承認、却下、再申請、重複の防止、入口を開いた時点の状態 | US4、FR-013、FR-038、FR-045 |
| `test_memberships.py` | 権限の付与と取り消し、除外と脱退、最後のオーナーの保護 | US4、FR-034、FR-037、FR-046、SC-012 |
| `test_residents.py` | ユーザー名の正規化と長さ、登録、端末の状態、切り替え、ログイン中のブラウザでの拒否 | US2、FR-017〜021、FR-044 |
| `test_resident_removal.py` | 利用者の登録解除、端末と同名の申請の後始末、同じ名前での再登録 | US3、FR-047 |
| `test_name_requests.py` | 申請、承認、却下、取り下げ、旧端末の解除、情報の非公開 | US5、FR-024〜030、SC-007、SC-010 |
| `test_notifications.py` | 通知の導出と役割による違い | FR-013、FR-025、FR-036 |
| `test_concurrency.py` | 同時の入力ミス、同名の登録、互いの権限の取り消しと除外、申請の同時処理 | FR-018、FR-026、FR-035、FR-037、FR-046 |

- `conftest.py` は専用の DB を使い、試験ごとに全テーブルを空にする。同時操作を確かめるため、トランザクションで包んで戻す方式は使わない。
- 現在時刻は差し替えられる形にして、期限を実時間を待たずに確かめる。
- 権限の網羅は、API の一覧と権限の期待値を表にしたパラメータ化試験にする。新しい API が表にないと失敗する形にして、確認漏れを防ぐ。

### frontend(Playwright)

| ファイル | 主な確認内容 | 対応 |
|---|---|---|
| `admin-auth.spec.ts` | 登録、ログイン、失敗表示、ログアウト、未ログイン時の移動、`next` の安全性 | US1 |
| `resident-start.spec.ts` | 入力、エラー表示、入力値の保持、再訪、切り替えと取り消し、入口以外と無効な入口の案内 | US2、SC-002、SC-003 |
| `resident-a11y.spec.ts` | 文字とボタンの実寸、画面内の操作数、タブレットの画面幅 | FR-022、FR-023 |
| `isolation.spec.ts` | 他グループと利用者の端末から管理画面が見えないこと、グループの切り替え(モーダル、同じ画面のまま移る)、利用者の登録解除、管理者と利用者の同時利用の拒否 | US3、FR-008、FR-044、FR-047、SC-004、SC-005 |
| `invites.spec.ts` | コードと QR の表示、リンクとコードのコピー、コード入りの入口、役割による表示の違い、発行、無効化、参加申請、権限の付与と取り消し、除外と脱退 | US4、FR-046 |
| `name-request.spec.ts` | 別の端末での申請、自動更新、承認、却下、取り下げ、旧端末の解除 | US5 |
| `demo.spec.ts` | 展示デモの通し(`--repeat-each=5`) | SC-001、SC-008 |
| `before-hydration.spec.ts` | JS の読み込みが遅くても、画面の準備ができる前の入力が失われないこと | US1、US2 |

- 利用者の端末と管理者は、別のブラウザコンテキストで表現する。
- 試験ごとに固有のメールアドレスとグループを API で作り、試験の間で状態を共有しない。
- Chromium のデスクトップとタブレットの画面幅で実行する。
- 30分の期限と同時操作は backend で確かめ、Playwright では扱わない。

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| 憲法の項目 | 判定 | 根拠 |
|---|---|---|
| I. 安全で優しい応答 | 合格 | 本機能にAI応答はない。利用者向けの文言は否定せず、次の行動を案内する(FR-023) |
| II. プライバシーとローカル処理 | 合格 | 会話データを扱わない。外部サービスを使わず、QR も端末内で生成する |
| III. AIの役割の限定 | 合格 | AIを使わない |
| IV. アクセシビリティ | **逸脱を記録** | 利用開始の入力はテキストのみ。下の Complexity Tracking を参照 |
| 技術スタック | 合格 | モノレポ、Next.js、FastAPI、MySQL を使用し、すべてノートPCの docker compose で起動する。推論用のPCと同時利用の基準は本機能では使わない。Ollama、VOICEVOX、STT は使う機能で追加する。`scripts/exhibit-hotspot.ps1` はサービスではなく、Windows のモバイルホットスポットを操作する補助なので、docker compose の外(ノートPCの PowerShell)で動かす。Windows のホットスポットは、Linux の仮想マシンで動くコンテナからは操作できないため |
| 開発プロセス | 合格 | 1機能 = 1spec = 1ブランチ = 1 worktree、Conventional Commits、範囲外の作り込みなし |
| 認証の範囲 | 合格 | 認証は管理者のみ。利用者はユーザー名と招待コードの入力のみで、パスワードを持たない(憲法 v2.0.0 の文言どおり) |

**Phase 1 後の再確認**: 合格(逸脱は上記の1件のみで、ユーザーが承認済み)。

**憲法 v2.0.0 での再確認**(2026-11-10): 合格。v1.0.0 では利用者の入力を「ユーザー名と所属グループ」と定めていて、本機能の招待コードと食い違っていた(analyze の C1)。改定でこの食い違いは解消した。

## Project Structure

### Documentation (this feature)

```text
specs/001-admin-auth/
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

```text
compose.yaml             # db、backend、frontend
env.example              # 環境変数の見本

scripts/
└── exhibit-hotspot.ps1  # 展示と実機の確認で使う、ノートPCのモバイルホットスポットの操作と Wi-Fi の QR の作成

backend/
├── pyproject.toml
├── Dockerfile
├── alembic/
├── db-init/             # 試験専用の DB を作る SQL
├── app/
│   ├── main.py
│   ├── config.py
│   ├── clock.py         # 試験で差し替えられる現在時刻
│   ├── errors.py        # エラーの形の統一
│   ├── db.py
│   ├── models.py
│   ├── schemas.py
│   ├── security.py      # パスワード、トークン、コード生成
│   ├── deps.py          # ログイン、端末、所属、オーナーの確認
│   ├── routers/         # auth、groups、entries、device、requests
│   └── services/        # entries、requests、memberships
└── tests/

frontend/
├── package.json
├── next.config.ts       # /api/* を backend へ転送
├── Dockerfile
├── src/
│   ├── app/
│   │   ├── (resident)/  # /、/e/[token]、/home
│   │   └── admin/       # ログイン、グループ、招待コード、申請、メンバー
│   ├── components/
│   └── lib/             # API クライアント、文言、ログインと端末の振り分け
└── e2e/                 # Playwright
```

**Structure Decision**: 憲法の定めるモノレポ構成とする。権限の判定は `backend/app/deps.py` に集約し、画面の分岐に頼らない(FR-033)。

## Complexity Tracking

| Violation | Why Needed | Simpler Alternative Rejected Because |
|-----------|------------|-------------------------------------|
| 憲法IV「音声入出力を主」に対し、利用開始の入力はテキストのみ | 音声認識は後の機能で提供する。招待コードは聞き間違えやすく、実利用でもテキストのみとユーザーが決定した | 本機能で音声入力を作ると音声認識の基盤を先取りすることになり、範囲外の作り込みになる。ユーザー名の音声入力は音声認識の機能の後に追加する |
