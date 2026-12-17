# Quickstart: 管理者認証と所属管理の検証

実装後に、機能が通しで動くことを確かめる手順です。API は [contracts/api.md](./contracts/api.md)、画面は [contracts/screens.md](./contracts/screens.md) を参照してください。

## 前提

- Docker(Compose v2 以降)
- ポート 3000 が空いていること(画面の試験を動かす場合は 3100 も)
- 画面の試験を動かす場合: ホストに Node.js 22 を入れ、`frontend/` で `npm ci` と `npx playwright install chromium` を実行しておくこと
- スマホやタブレットの実機で試す場合と展示: Windows のノートPC(モバイルホットスポットが使えること)。Wi-Fi の QR を `frontend/` の `qrcode` パッケージで作るので、ホストに Node.js 22 を入れ、`frontend/` で `npm ci` を実行しておくこと

## 起動

```powershell
docker compose up --build -d
docker compose ps
```

**期待する結果**: `db`、`backend`、`frontend` がすべて起動し、`http://localhost:3000/admin/login` が開く。マイグレーションは backend の起動時に適用される。

### スマホやタブレットの実機で試す(モバイルホットスポット)

開発中の実機の確認と展示で、同じ手順を使います。ノートPCのモバイルホットスポットに端末をつなぎます。インターネットにはつながりませんが、kikumimi は LAN の中だけで動くので足ります。

1. ホットスポットを開始する。Wi-Fi の QR が別のウィンドウで開き、PC のアドレス(ふつうは `192.168.137.1`)が表示される。

   ```powershell
   powershell -ExecutionPolicy Bypass -File scripts/exhibit-hotspot.ps1 start
   ```

2. リポジトリのルートの `.env` に、表示されたアドレスを設定する。入口のリンクと QR はこの値から作るので、`localhost` のままだと端末で開けない。

   ```text
   APP_BASE_URL=http://192.168.137.1:3000
   ```

3. 起動する(起動済みなら起動し直す)。backend は設定を起動のときにしか読まない。

   ```powershell
   docker compose up --build -d
   ```

4. もう一度 `status` を実行し、`APP_BASE_URL` の食い違いの警告(黄色の文字)が出ないことを確かめる。

   ```powershell
   powershell -ExecutionPolicy Bypass -File scripts/exhibit-hotspot.ps1 status
   ```

5. 端末で Wi-Fi の QR を読み取ってつなぎ、表示された URL(`http://192.168.137.1:3000/admin/login`)が開くことを確かめる。PC の中からの確認(`Test-NetConnection`)だけでは、ファイアウォールで止められていても気づけない。
6. 管理画面はノートPCで `http://localhost:3000` から操作する。招待コードの画面の QR を端末で読み取って試す。
7. 終わったらホットスポットを停止する。

   ```powershell
   powershell -ExecutionPolicy Bypass -File scripts/exhibit-hotspot.ps1 stop
   ```

- `APP_BASE_URL` は `.env` で切り替え、`backend/app/config.py` の既定値(`http://localhost:3000`)は変えない。`.env` はコミットしないので、PC ごとの設定にできる。
- 同時につなげるのは、Windows では最大8台(スクリプトの「最大」の値)。
- インターネットにつながらない Wi-Fi なので、端末がモバイル通信に切り替えて開けないことがある。その場合は、端末の Wi-Fi の設定で「インターネットなしでも接続を維持する」を選ぶ。
- `scripts/wifi-qr.png` はパスワードを含むので、コミットしない(`.gitignore` 済み)。

## 自動試験

```powershell
docker compose exec backend uv run pytest
docker compose exec backend uv run ruff check .
docker compose exec frontend npm run lint
docker compose exec frontend npx tsc --noEmit
```

**期待する結果**: すべて成功する。backend の試験は専用の DB を使い、デモのデータを消さない。

画面の試験を実行し、展示デモの流れ(SC-008)を5回連続で試します。試験の一覧は [plan.md](./plan.md) の「テスト方針」を参照してください。

画面の試験は、試験専用のアプリ(`http://localhost:3100`、DB は `kikumimi_e2e`)に対して動かします。試験は管理者やグループを大量に作るので、手で試すときのアプリ(`:3000`、DB は `kikumimi`)を試験のデータで埋めないためです。

```powershell
docker compose --profile e2e up --build -d
Set-Location frontend
npx playwright test
npx playwright test e2e/demo.spec.ts --repeat-each=5
```

- 止めるときは `docker compose --profile e2e down`。`--profile e2e` を付けないと試験用のコンテナが残る。
- frontend のコードを変えたら、試験用の frontend も作り直す(`--build`)。画面はイメージに焼き込まれている。
- ボリュームを作ったのがこの手順より前の場合は `kikumimi_e2e` がまだないので、一度だけ作ってから試験用の backend を起動し直す(マイグレーションは backend の起動時に適用される)。SQL はコンテナの中のファイルを読ませる。PowerShell 5.1 でホストからパイプで渡すと、日本語のコメントの文字コードが変わって SQL が壊れる。

  ```powershell
  docker compose exec db sh -c 'mysql -uroot -p"$MYSQL_ROOT_PASSWORD" < /docker-entrypoint-initdb.d/02-create-e2e-db.sql'
  docker compose --profile e2e restart backend-e2e
  ```

- 試験のデータを消したいときは、DB を消して上と同じ手順で作り直す。SQL を `-e "..."` で渡さないのは、PowerShell 5.1 が引数の中の `"` を落として SQL が分かれてしまうため。

  ```powershell
  docker compose exec db sh -c 'echo DROP DATABASE IF EXISTS kikumimi_e2e | mysql -uroot -p"$MYSQL_ROOT_PASSWORD"'
  docker compose exec db sh -c 'mysql -uroot -p"$MYSQL_ROOT_PASSWORD" < /docker-entrypoint-initdb.d/02-create-e2e-db.sql'
  docker compose --profile e2e restart backend-e2e
  ```

## 手動の確認シナリオ

各シナリオは新しいブラウザのプロファイル(シークレットウィンドウなど)で始めます。

### 1. 管理者とグループ(US1)

1. `/admin/register` で名前、メールアドレス、パスワードを入力して登録し、グループを作成する。
2. ログアウトして、`/admin/groups/...` を直接開く。
3. 再度ログインする。

**期待する結果**: 手順2ではログイン画面に移動する。手順3では作成したグループが表示される。誤ったパスワードでは、どちらの誤りかを明かさないメッセージが出る。

### 2. 利用者の利用開始(US2)

1. 招待コードの画面で、利用者用の入口を開き、コードを確認する。
2. 別のブラウザのプロファイルで入口を開き、ユーザー名とコードを入力する。
3. ブラウザを閉じて開き直し、`/` を開く。
4. `/admin/groups/...` を開く。
5. 「利用者を切り替える」を選んで確定する。

**期待する結果**: 手順3では入力なしで5秒以内に `/home` が表示される。手順4では管理画面の内容は表示されない。手順5では同じ入口の入力画面に戻り、管理者の利用者一覧には元の利用者が残る。

### 3. 利用者一覧の隔離(US3)

1. 別の管理者で別のグループを作る。
2. その管理者で、1つ目のグループの URL を開く。
3. 同じ管理者でもう1つグループを作り、タブレットで招待コードの画面を開く。
4. 「グループを切り替える」を押し、モーダルの一覧からもう一方のグループを指で選ぶ。Esc と背景の押下で、選ばずに閉じられることも試す。

**期待する結果**: 手順2では404の画面が表示され、1つ目のグループの情報は見えない。手順4では、長いグループ名も切れずに表示され、選び間違えずに押せる。選んだグループの招待コードの画面に、同じ画面のまま移る。

### 4. コードと参加申請(US4)

1. オーナーが管理者用コードを発行し、別の管理者が入口からコードを入力する。
2. 承認の前に、その管理者でグループの URL を開く。
3. オーナーが承認し、メンバーの権限で招待コードの画面を開く。
4. 利用者の入口で、誤ったコードを5回入力する。
5. 管理画面を確認し、利用者用コードを再発行する。
6. オーナーが1名の状態で、自分の権限を取り消す。

7. 招待コードの画面で、利用者用のコード入りの QR を別の端末で読み取る。
8. 利用者用コードを再発行しようとする。

**期待する結果**: 手順2では情報が見えない。手順3では管理者用のコードと入口が表示されない。手順7ではコードが入力済みで、ユーザー名の入力だけで始められ、アドレスバーにコードが残らない。手順8では、コード入りの QR が使えなくなることが先に表示される。手順4の5回目でコードが無効になり、正しいコードも受け付けない。手順5では全管理者に通知が見え、再発行で再び使える。手順6は拒否され、理由が表示される。

管理者用コードの30分の期限と同時操作は、自動試験で確認します。

### 5. 同名の申請(US5)

1. 別の端末で、登録済みの名前と正しいコードを入力する。
2. 管理者が申請を却下する。
3. その端末で別の名前を入力して登録し、「利用者を切り替える」で解除する。
4. 別の端末で元の名前を入力し、管理者が承認する。
5. 元の名前を使っていた端末を開き直す。

**期待する結果**: 手順1の端末は確認待ちになり、既存の利用者の情報は表示されない。手順2では見分けのつく名前を入力するよう案内される。手順4では申請した端末が既存の利用者として使える。手順5の端末は登録が解除され、入力画面が表示される。

## 展示での運用の注意

### 展示の起動手順

会場の Wi-Fi やルーターは使わず、来場者のスマホをノートPCのモバイルホットスポットにつなぐ。

1. `.env` に `DEVICE_TTL_MINUTES=30` を設定する。来場者の端末は登録から30分で未登録に戻る。施設で使うときは設定しない。
2. 「[スマホやタブレットの実機で試す](#スマホやタブレットの実機で試すモバイルホットスポット)」の手順1〜5で、ホットスポットの開始、`APP_BASE_URL` の設定、起動、手持ちのスマホでの確認を行う。
3. ノートPCの画面に、Wi-Fi の QR のウィンドウと、招待コードの画面の展示用(コード入り)の QR を並べて表示する。来場者は Wi-Fi の QR、入口の QR の順に読み取る。
4. 展示が終わったら、ホットスポットを停止し、`docker compose down` で止める。

- 体験は同時に3台までを想定している。接続の上限(8台)を埋めないよう、終わった来場者には Wi-Fi を切ってもらうよう案内する。
- ホットスポットのパスワードは、展示の前に Windows の設定で推測されにくいものに変えておく。QR は次の `start` か `qr` で作り直される。

### その他

- 来場者には、利用者用の「展示用(コード入り)」の QR を見せる。
- コード入りの QR は、ノートPCの画面に表示することを推奨する。利用者用コードを再発行すると、印刷した QR は古いコードのままになる。古い QR を使うと入力ミスに数えられ、新しいコードまで無効になりうる(R17)。
- 印刷した QR を使う場合は、再発行のたびに印刷し直す。
- 同じ名前の申請が来たら、管理画面で却下する。POP では、ほかの人と重ならないニックネームを案内する。

## 片付け

```powershell
docker compose down
```

デモのデータも消す場合は `docker compose down -v` を使います。DB の内容がすべて消えるので注意してください。
