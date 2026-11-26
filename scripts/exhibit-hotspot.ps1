<#
  展示会で、来場者のスマホをノートPCにつなぐためのモバイルホットスポットを操作する。

  会場にインターネットがなくても、ルーターを持ち込まずに済むよう、ノートPC自身を
  アクセスポイントにする。kikumimi は LAN の中だけで動かすので(憲法II)、
  インターネットにつながらない Wi-Fi で足りる。

  使い方(リポジトリのルートで、PowerShell で実行):
    powershell -ExecutionPolicy Bypass -File scripts/exhibit-hotspot.ps1 status   # 状態を見る(何も変えない)
    powershell -ExecutionPolicy Bypass -File scripts/exhibit-hotspot.ps1 start    # 開始する
    powershell -ExecutionPolicy Bypass -File scripts/exhibit-hotspot.ps1 stop     # 停止する
    powershell -ExecutionPolicy Bypass -File scripts/exhibit-hotspot.ps1 qr       # Wi-Fi の QR だけを作る

  start と qr では、スマホのカメラで読み取ると接続できる Wi-Fi の QR を
  scripts/wifi-qr.png に作り、別のウィンドウで開く。パスワードを含むのでコミットしない(.gitignore)。
  QR を kikumimi の画面に出さないのは、アプリに Wi-Fi のパスワードを持たせないためである。
  QR は frontend の qrcode パッケージで作るので、インターネットなしで作れる。
  先に frontend で npm ci を済ませておくこと。

  設定画面のスイッチはインターネットがないとオンにできないので、
  PC の中だけにある仮想の接続「vEthernet (Default Switch)」を元にして、API から開始する。
  ネットワーク名(SSID)とパスワードは変えず、今の設定をそのまま表示する。

  このファイルは BOM 付きの UTF-8 で保存する。Windows PowerShell 5.1 は BOM のないファイルを
  Shift_JIS として読み、日本語の文字列が壊れるためである。
#>
param(
  [ValidateSet("status", "start", "stop", "qr")]
  [string]$Action = "status",
  # qrcode パッケージを探す場所。リポジトリのどこに置かれても動くよう、このファイルの場所から決める
  [string]$FrontendDir = (Join-Path $PSScriptRoot "..\frontend")
)

function New-WifiQr([string]$ssid, [string]$passphrase) {
  $output = Join-Path $PSScriptRoot "wifi-qr.png"
  # Wi-Fi の QR の形式では、\ ; , : " を \ で逃がす必要がある。node 側でまとめて処理する。
  # 名前やパスワードに記号が入っても壊れないよう、引数ではなく環境変数で渡す
  $env:KIKUMIMI_SSID = $ssid
  $env:KIKUMIMI_PASS = $passphrase
  $env:KIKUMIMI_OUT = $output
  $js = @'
const QRCode = require("qrcode");
const esc = (s) => s.replace(/([\\;,:"])/g, "\\$1");
const text = `WIFI:T:WPA;S:${esc(process.env.KIKUMIMI_SSID)};P:${esc(process.env.KIKUMIMI_PASS)};;`;
QRCode.toFile(process.env.KIKUMIMI_OUT, text, { width: 480, margin: 4 })
  .then(() => console.log(text))
  .catch((e) => { console.error(e.message); process.exit(1); });
'@
  Push-Location $FrontendDir
  try {
    $text = $js | node -
    if ($LASTEXITCODE -ne 0) { throw "QR を作れませんでした。frontend で npm ci を済ませたか確かめてください。" }
  } finally {
    Pop-Location
    Remove-Item Env:KIKUMIMI_SSID, Env:KIKUMIMI_PASS, Env:KIKUMIMI_OUT -ErrorAction SilentlyContinue
  }
  Write-Host ("Wi-Fi の QR の中身: " + $text)
  Write-Host ("Wi-Fi の QR を作りました: " + $output) -ForegroundColor Green
  Start-Process $output
}

# 入口の QR は APP_BASE_URL から作るので、ホットスポットのアドレスと違うと、
# 来場者が QR を読み取っても開けない。展示の直前に気づけるよう、食い違いを知らせる
function Test-AppBaseUrl([string]$ip) {
  $envFile = Join-Path $PSScriptRoot "..\.env"
  $line = if (Test-Path $envFile) {
    Get-Content $envFile | Where-Object { $_ -match "^\s*APP_BASE_URL\s*=" } | Select-Object -Last 1
  }
  $value = if ($line) { ($line -split "=", 2)[1].Trim() } else { "(未設定。既定値は http://localhost:3000)" }
  Write-Host ("APP_BASE_URL: " + $value)
  if ($value -notlike "*//${ip}:*" -and $value -notlike "*//$ip") {
    Write-Host ("APP_BASE_URL が http://" + $ip + ":3000 ではありません。.env を直して docker compose up -d で起動し直してください。") -ForegroundColor Yellow
  }
}

$ErrorActionPreference = "Stop"
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Networking.Connectivity.NetworkInformation, Windows.Networking.Connectivity, ContentType = WindowsRuntime]
$null = [Windows.Networking.NetworkOperators.NetworkOperatorTetheringManager, Windows.Networking.NetworkOperators, ContentType = WindowsRuntime]

# WinRT の非同期処理(IAsyncOperation)を、PowerShell 5.1 で待つための補助
$asTask = [System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
  $_.Name -eq "AsTask" -and $_.GetParameters().Count -eq 1 -and
  $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'
} | Select-Object -First 1
function Wait-WinRT($operation, [Type]$resultType) {
  $task = $asTask.MakeGenericMethod($resultType).Invoke($null, @($operation))
  $null = $task.Wait(-1)
  return $task.Result
}

$Tethering = [Windows.Networking.NetworkOperators.NetworkOperatorTetheringManager]
$Info = [Windows.Networking.Connectivity.NetworkInformation]

$internet = $Info::GetInternetConnectionProfile()
Write-Host ("インターネット接続: " + $(if ($internet) { $internet.ProfileName } else { "なし" }))

# $profile は PowerShell の自動変数($PROFILE)と同じ名前で上書きしてしまうので、別の名前にする
$sourceProfile = $Info::GetConnectionProfiles() | Where-Object { $_.ProfileName -eq "vEthernet (Default Switch)" } | Select-Object -First 1
if (-not $sourceProfile) {
  Write-Host "vEthernet (Default Switch) の接続が見つかりません。Hyper-V の既定のスイッチが無効の可能性があります。" -ForegroundColor Red
  exit 1
}
Write-Host ("元にする接続: " + $sourceProfile.ProfileName + " / テザリング可否: " + $Tethering::GetTetheringCapabilityFromConnectionProfile($sourceProfile))

$manager = $Tethering::CreateFromConnectionProfile($sourceProfile)
$config = $manager.GetCurrentAccessPointConfiguration()

switch ($Action) {
  "start" {
    Write-Host "開始しています..."
    $result = Wait-WinRT ($manager.StartTetheringAsync()) ([Windows.Networking.NetworkOperators.NetworkOperatorTetheringOperationResult])
    Write-Host ("開始の結果: " + $result.Status + " " + $result.AdditionalErrorMessage)
  }
  "stop" {
    Write-Host "停止しています..."
    $result = Wait-WinRT ($manager.StopTetheringAsync()) ([Windows.Networking.NetworkOperators.NetworkOperatorTetheringOperationResult])
    Write-Host ("停止の結果: " + $result.Status + " " + $result.AdditionalErrorMessage)
  }
}

Write-Host ("状態: " + $manager.TetheringOperationalState + " / 接続中の台数: " + $manager.ClientCount + " / 最大: " + $manager.MaxClientCount)
Write-Host ("ネットワーク名(SSID): " + $config.Ssid)
Write-Host ("パスワード: " + $config.Passphrase)
if ($Action -eq "start" -or $Action -eq "qr") {
  New-WifiQr $config.Ssid $config.Passphrase
}

if ($manager.TetheringOperationalState -eq "On") {
  # Windows のホットスポットは、PC 側に 192.168.137.x を割り当てる。スマホからはこのアドレスで開く
  $address = Get-NetIPAddress -AddressFamily IPv4 -ErrorAction SilentlyContinue |
    Where-Object { $_.IPAddress -like "192.168.137.*" } | Select-Object -First 1
  if ($address) {
    Write-Host ("PC のアドレス: " + $address.IPAddress) -ForegroundColor Green
    Write-Host ("スマホで開く URL: http://" + $address.IPAddress + ":3000/admin/login") -ForegroundColor Green
    Test-AppBaseUrl $address.IPAddress
    # PC から PC への確認なので、ファイアウォールでスマホからの接続が止められていても True になる。
    # 最初の1回は、スマホで上の URL を開いて確かめること
    $reachable = Test-NetConnection -ComputerName $address.IPAddress -Port 3000 -WarningAction SilentlyContinue
    Write-Host ("PC 自身からポート 3000 に届くか: " + $reachable.TcpTestSucceeded)
  } else {
    Write-Host "192.168.137.x のアドレスがまだ割り当てられていません。数秒待って status で確かめてください。"
  }
}
