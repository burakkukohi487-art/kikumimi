# Research: 管理者認証と所属管理

Technical Context に未解決の項目はない。各パッケージの版は 2026-11-06 時点の npm と PyPI で確認した。

## R1. ブラウザと API の接続

- **Decision**: ブラウザは Next.js とだけ通信し、`next.config.ts` の rewrites で `/api/*` を FastAPI へ転送する。SSR は内部 URL(`BACKEND_URL`)へ Cookie を付けて問い合わせる。
- **Rationale**: 同一オリジンになり、Cookie と CORS の設定が単純になる。
- **Alternatives**: ブラウザから FastAPI へ直接接続する案は、CORS と別オリジンの Cookie の管理が増えるため不採用。

## R2. 管理者のログイン状態

- **Decision**: ランダムなトークンを HttpOnly・SameSite=Lax の Cookie に入れ、サーバーにはそのハッシュと期限(発行から7日)を保存する。ログアウトでは記録を削除する。
- **Rationale**: 「ログアウトすると直ちに無効」(FR-006)を確実に満たせる。
- **Alternatives**: JWT は失効の管理が別途必要になるため不採用。

## R3. パスワードの保管

- **Decision**: argon2-cffi の既定値で Argon2id ハッシュにする。長さは8〜128文字。未登録のメールアドレスでもダミーの検証を行う。
- **Rationale**: FR-004 を満たす。処理時間の差からメールアドレスの登録有無を推測されにくくする(FR-005)。
- **Alternatives**: bcrypt も使えるが、新規開発では Argon2id を優先する。

## R4. 端末の記憶

- **Decision**: 初回の登録または申請のときに端末トークンを発行し、HttpOnly の Cookie に保存する。サーバーにはハッシュのみ保存する。`devices.resident_id` を UNIQUE にして、端末と利用者の1対1を保証する(FR-020)。
- **Rationale**: スクリプトから読めない形で保存でき、旧端末の解除(FR-027)もサーバー側で完結する。
- **Alternatives**: localStorage は SSR から読めず、スクリプトからも読めるため不採用。

## R5. Cookie の期限

- **Decision**: 端末の Cookie は有効期限を400日とし、利用者画面を開くたびに `POST /api/device/touch` で延長する。
- **Rationale**: Chrome は Cookie の期限を最大400日に制限する。Next.js の Server Component からは Cookie を更新できないため、クライアント側の呼び出しで更新する。
- **Alternatives**: 期限を延長しない案は、長期利用者が突然未登録の端末に戻るため不採用。
- **展示での有効期間**: `DEVICE_TTL_MINUTES` を設定すると、端末の作成時刻からその分を過ぎた端末をサーバー側で未登録として扱い、延長もしない。展示では30分にする(spec の Assumptions)。Cookie の期限だけで切ると、開くたびの延長で使い続ける人が切れず、Cookie を書き換えれば延ばせてしまうため、サーバー側で判定する。Cookie の Max-Age は、400日と残りの期間の短いほうにする。
- **切り替えの方法**: コードを書き換えず、環境変数で切り替える。戻し忘れて施設での利用まで30分で切れるのを防ぐためである。

## R6. 入口とコードの保持

- **Decision**: グループと種別(利用者用、管理者用)ごとに1行の `group_entries` を持ち、入口のトークン、現在のコード、期限、入力ミス回数を入れる。再発行では行を上書きし、無効化では `code` を NULL にする。コードは画面で再確認できるよう平文で保存する。
- **Rationale**: 「種別ごとに有効なコードは最大1つ」(FR-011、FR-014)と、別の用途のコードを受け付けないこと(FR-009)が構造で保証される。`code` の UNIQUE で重複も防げる(FR-010)。
- **Alternatives**: コードの履歴テーブルは、履歴を使う要件がないため不採用。ハッシュ保存は、管理者がコードを再確認できなくなるため不採用。
- **注意**: コードの秘匿性は DB のアクセス管理に依存する。

## R7. 同時操作の制御

- **Decision**: 入口の処理は `group_entries` の行を `SELECT ... FOR UPDATE` で、所属の変更は `care_groups` の行を同様にロックする。申請の処理は `UPDATE ... WHERE status='pending'` の更新件数で最初の処理だけを有効にする。
- **Rationale**: 入力ミスの回数(FR-035)、同名の判定(FR-018)、最後のオーナーの保護(FR-037)、最初の処理の優先(FR-026)をグループ単位で直列化できる。規模が小さいためロックの競合は問題にならない。
- **Alternatives**: 楽観ロックは再試行の処理が増えるため不採用。
- **分離レベル**: DB の接続は `READ COMMITTED` にする。MySQL 既定の REPEATABLE READ では、ロックの前にログインの確認などで読んだスナップショットのまま判定が進み、ロックを待った後も最新の同名やオーナー数が見えないためである。

## R8. 他グループの情報の隠し方

- **Decision**: 所属していないグループへのアクセスは、存在の有無にかかわらず 404 を返す。所属しているがオーナーではない場合は 403 を返す。グループなどの ID には UUIDv4 を使う。
- **Rationale**: FR-031 を満たし、連番から件数も推測されない。

## R9. 通知の実現方法

- **Decision**: 通知用のテーブルは作らず、未処理の参加申請と同名申請、`disabled_reason = too_many_failures` の入口から一覧を導出する。管理画面は30秒ごと、確認待ちの端末は5秒ごとに再取得する。
- **Rationale**: 処理が済むか再発行すると通知が自然に消え、重複もしない。プッシュ配信は要件にない。
- **Alternatives**: WebSocket と通知テーブルは、範囲外の作り込みになるため不採用。

## R10. ユーザー名の比較

- **Decision**: 前後の空白(全角を含む)を除き Unicode NFC に正規化して、`utf8mb4_bin` で完全一致を比較する。長さは文字数(コードポイント)で1〜20とする。
- **Rationale**: MySQL の既定の照合順序は、大文字と小文字などを同一視する場合があり、「表記が異なる名前は別」という要件に反する。
- **Alternatives**: NFKC は半角カナと全角カナを同一視するが、要件にないため採用しない。

## R11. QR コード

- **Decision**: `qrcode` パッケージで、管理画面のブラウザ内で生成する。入口の URL は `APP_BASE_URL` を基準に作る。
- **Rationale**: 外部サービスに送らずに済む(憲法II)。展示会では、タブレットから届く LAN 内のアドレスを `APP_BASE_URL` に設定できる。
- **注意**: `localhost` のままでは他の端末から QR を読み取っても開けない。

## R12. Cookie の Secure 属性

- **Decision**: `COOKIE_SECURE` で切り替え、開発と展示会の LAN では false、HTTPS の環境では true にする。
- **Rationale**: Secure が有効だと、HTTP の LAN で Cookie が保存されない。
- **注意**: HTTP では通信が暗号化されない。実利用の前に HTTPS と `COOKIE_SECURE=true` が必須である。ブラウザのマイクも `localhost` 以外では HTTPS を要求するので、音声入力の機能を展示会の LAN で動かすには HTTPS が必要になる。HTTPS の対応は、音声入力の spec に含める。

## R13. CSRF 対策

- **Decision**: SameSite=Lax の Cookie と、更新系 API での JSON の必須化で対応する。
- **Rationale**: 他サイトのフォームからの送信を防げる。同一オリジンの構成なのでトークン方式は追加しない。
- **本文のない更新系 API**(ログアウト、発行、承認など): JSON の必須化は効かないので、SameSite=Lax の Cookie で守る。他サイトからの POST には Cookie が付かない。

## R14. DB 接続とマイグレーション

- **Decision**: SQLAlchemy の同期 API と PyMySQL を使い、Alembic のマイグレーションを backend コンテナの起動時に適用する。
- **Rationale**: 同時利用が少なく非同期の利点が小さい。起動時の適用で compose の一度の起動でデモ環境が整う。
- **Alternatives**: 非同期ドライバは、試験とトランザクションの構成が複雑になるため不採用。

## R15. 試験の方針

- **Decision**: backend は pytest + TestClient で、専用の DB を使う実 MySQL に対して試験する。SQLite では代用しない。frontend は Playwright で全ユーザーストーリーの流れを試験する。範囲は [plan.md](./plan.md) の「テスト方針」に記す。
- **Rationale**: 行ロック、照合順序、UNIQUE の挙動は実 DB でしか確かめられない。要介護者の情報を扱うので、権限はすべての API で確かめる。画面の振り分けと複数端末の流れは、ブラウザでなければ確かめられない。
- **Alternatives**: 画面部品の単体試験は、ユーザーの指定どおり Playwright に一本化するため作らない。

## R16. TypeScript の版

- **Decision**: TypeScript 5.9.3 を使い、`package-lock.json` で固定する。
- **Rationale**: Next.js 16.4.5 の `create-next-app` の既定の版である。2026-11-06 に一時プロジェクトで `tsc`、ESLint、`next build` の成功を確認した。
- **Alternatives**: TypeScript 7.0.2 は `tsc` と `next build` は成功したが、ESLint が `typescript-eslint does not support TS 7.0` で停止した。`typescript-eslint` 8.72.1 の対応範囲は `>=4.8.4 <6.1.0` である。TypeScript 6.0 も対応範囲内だが、既定の版を優先する。
- **見直しの条件**: `typescript-eslint` が TypeScript 7 に対応したら更新を検討する。

## R17. 展示用のコード入りの入口

- **Decision**: 利用者用の入口に、現在のコードをクエリに含めた URL(`/e/<entry_token>?code=<code>`)と QR を用意する(FR-042)。入力画面はコードを入力済みにし、表示後に `history.replaceState` でアドレスバーからコードを消す。コードの照合と入力ミスの数え方は、手で入力した場合と同じにする。
- **Rationale**: 展示では来場者が自分のスマホで始める。1人の入力ミスが5回続くとコードが無効になり、後の来場者が全員止まるので、コードを入力させないようにする。展示ではコードを POP に載せる時点で公開と同じなので、URL に含めても秘匿性は下がらない。
- **Alternatives**: 入力ミスによる無効化をやめる案は、施設での保護がなくなるため不採用。コード入りの入口を数え方の例外にする案は、手入力と区別できないため不採用。
- **注意**: 再発行すると、印刷したコード入りの QR は古いコードのままになる。古い QR を使うと入力ミスに数えられ、新しいコードまで無効になりうる。そのため再発行の前に注意を表示し、展示では QR をノートPCの画面に表示するか、再発行のたびに印刷し直す。
