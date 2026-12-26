#Requires -Version 5.1
<#
.SYNOPSIS
  One-command isolated CHAMP-02 HTTPS stand: new temp dir, ephemeral secret, local CA, API + Web.
.NOTES
  Does not deploy. Does not use staging/production DB.
  Does not open router ports. Local Wi-Fi only.
  Does not delete C:\tmp\champ01_stand.
  Launch from a clean checkout/worktree without real .env files.
#>
param(
  [int]$ApiPort = 8022,
  [int]$WebPort = 3022,
  [string]$StandDir = "",
  [switch]$SkipSeed
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
$ApiDir = Join-Path $Root "services\api"
$WebDir = Join-Path $Root "apps\web"
$VenvPython = "C:\tmp\mw_event_api_venv\Scripts\python.exe"
$Uvicorn = "C:\tmp\mw_event_api_venv\Scripts\uvicorn.exe"

if (-not $StandDir) {
  $StandDir = Join-Path "C:\tmp" ("champ02_iso_" + (Get-Date -Format "yyyyMMdd_HHmmss"))
}
$StandDirFull = [System.IO.Path]::GetFullPath($StandDir)
if ($StandDirFull -like "*\champ01_stand" -or $StandDirFull -like "*\champ01_stand\*") {
  throw "CHAMP-02 не использует и не удаляет прежний стенд C:\tmp\champ01_stand. Задайте новый -StandDir."
}

$DbPath = Join-Path $StandDirFull "champ02.db"
$DataDir = Join-Path $StandDirFull "data"
$CertDir = Join-Path $StandDirFull "certs"
$LogDir = Join-Path $StandDirFull "logs"
$PidFile = Join-Path $StandDirFull "stand.pids"
$SecretFile = Join-Path $StandDirFull "session.secret"
$MetaFile = Join-Path $StandDirFull "stand.meta.txt"

if (-not (Test-Path $VenvPython)) {
  throw "Нет Python venv: $VenvPython"
}
if (-not (Test-Path $Uvicorn)) {
  throw "Нет uvicorn: $Uvicorn"
}

$forbiddenEnv = @(
  (Join-Path $Root ".env"),
  (Join-Path $ApiDir ".env"),
  (Join-Path $WebDir ".env.local"),
  (Join-Path $WebDir ".env")
)
foreach ($envFile in $forbiddenEnv) {
  if (Test-Path $envFile) {
    throw "Изолированный стенд нельзя запускать из checkout с реальным env-файлом: $envFile. Используйте чистый worktree."
  }
}

function Clear-ExternalAdapterEnv {
  $names = @(
    "SMTP_HOST", "SMTP_PORT", "SMTP_USER", "SMTP_PASSWORD", "SMTP_FROM", "SMTP_USE_TLS",
    "OPENAI_API_KEY", "OPENAI_BASE_URL", "OPENAI_MODEL", "OPENAI_TIMEOUT_SECONDS",
    "TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID", "TELEGRAM_TOKEN", "TELEGRAM_API_ID", "TELEGRAM_API_HASH",
    "MAX_BOT_TOKEN", "MAX_TOKEN",
    "FVLS_CONTRACTS_BASE_URL", "FVLS_CONTRACTS_CLIENT_ID", "FVLS_CONTRACTS_CLIENT_SECRET",
    "REDIS_URL", "DATABASE_URL", "SECRET_KEY", "DATA_DIR", "APP_ENV"
  )
  foreach ($name in $names) {
    Remove-Item -Path "Env:$name" -ErrorAction SilentlyContinue
  }
  $env:SMTP_HOST = ""
  $env:SMTP_FROM = ""
  $env:SMTP_USER = ""
  $env:SMTP_PASSWORD = ""
  $env:OPENAI_API_KEY = ""
  $env:ENABLE_EVENT_REPORT_LLM = "0"
  $env:ENABLE_EVENT_REPORT_STT = "0"
  $env:ENABLE_FVLS_CONTRACTS = "0"
  $env:ENABLE_FVLS_MEDIA = "0"
  $env:ENABLE_FVLS_PROFILE = "0"
  $env:ENABLE_FVLS_FINANCE = "0"
}

function New-EphemeralSecret {
  $bytes = New-Object byte[] 32
  $rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
  try {
    $rng.GetBytes($bytes)
  } finally {
    $rng.Dispose()
  }
  return [Convert]::ToBase64String($bytes)
}

New-Item -ItemType Directory -Force -Path $StandDirFull, $DataDir, $CertDir, $LogDir | Out-Null

function Get-StandLanIp {
  $candidates = Get-NetIPAddress -AddressFamily IPv4 -ErrorAction SilentlyContinue |
    Where-Object {
      $_.IPAddress -notlike "127.*" -and
      $_.IPAddress -notlike "169.254.*" -and
      $_.PrefixOrigin -ne "WellKnown" -and
      $_.InterfaceAlias -notmatch "WSL|vEthernet|VPN|Loopback|NetProxy|Default Switch"
    }
  $wifi = $candidates | Where-Object { $_.InterfaceAlias -match "Wi-?Fi|Беспровод|Wireless" } | Select-Object -First 1
  if ($wifi) { return $wifi.IPAddress }
  $lan = $candidates | Where-Object { $_.IPAddress -like "192.168.*" -or $_.IPAddress -like "10.*" } | Select-Object -First 1
  if ($lan) { return $lan.IPAddress }
  return "127.0.0.1"
}

function Test-PortFree([int]$Port) {
  $busy = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue
  return -not $busy
}

if (-not (Test-PortFree $ApiPort)) {
  throw "Порт API $ApiPort занят. Остановите процесс на этом порту или задайте -ApiPort. Прежний стенд champ01 не удаляется автоматически."
}
if (-not (Test-PortFree $WebPort)) {
  throw "Порт Web $WebPort занят. Остановите процесс на этом порту или задайте -WebPort. Прежний стенд champ01 не удаляется автоматически."
}

$LanIp = Get-StandLanIp
$ApiLocal = "https://127.0.0.1:$ApiPort"
$WebLocal = "https://127.0.0.1:$WebPort"
$ApiLan = "https://${LanIp}:$ApiPort"
$WebLan = "https://${LanIp}:$WebPort"

$certArgs = @("$Root\scripts\champ01_make_local_certs.py", "--out-dir", $CertDir, "--ip", "127.0.0.1", "--ip", $LanIp, "--force")
& $VenvPython @certArgs
if ($LASTEXITCODE -ne 0) { throw "Не удалось выпустить локальный сертификат стенда." }

$CaCert = Join-Path $CertDir "ca-cert.pem"
$ServerCert = Join-Path $CertDir "server-cert.pem"
$ServerKey = Join-Path $CertDir "server-key.pem"

$certCheck = @"
import ssl, sys
from datetime import datetime, timezone
from pathlib import Path
ca = Path(sys.argv[1])
server = Path(sys.argv[2])
ctx = ssl.create_default_context(cafile=str(ca))
cert = ssl._ssl._test_decode_cert(str(server))
not_after = cert.get("notAfter")
print("server_notAfter=" + str(not_after))
print("server_subject=" + str(cert.get("subject")))
print("server_issuer=" + str(cert.get("issuer")))
if not not_after:
    raise SystemExit("server cert has no notAfter")
"@
& $VenvPython -c $certCheck $CaCert $ServerCert
if ($LASTEXITCODE -ne 0) { throw "Проверка серверного сертификата не прошла." }

# Isolated copy DB lives only in the new stand dir.
if (Test-Path $DbPath) { Remove-Item $DbPath -Force }

$cors = @(
  $WebLocal,
  "https://localhost:$WebPort",
  $WebLan
) | Select-Object -Unique

Clear-ExternalAdapterEnv
$SecretKey = New-EphemeralSecret
Set-Content -Path $SecretFile -Value $SecretKey -Encoding ASCII
$env:APP_ENV = "development"
$env:DATABASE_URL = "sqlite:///$($DbPath.Replace('\','/'))"
$env:DATA_DIR = $DataDir
$env:SECRET_KEY = $SecretKey
$env:CORS_ORIGINS = ($cors -join ",")
$env:PUBLIC_WEB_URL = $WebLan
$env:API_PUBLIC_URL = $ApiLan

$HeadSha = (& git -C $Root rev-parse HEAD).Trim()
@"
sha=$HeadSha
stand_dir=$StandDirFull
api_port=$ApiPort
web_port=$WebPort
lan_ip=$LanIp
smtp=off
llm=off
telegram=off
secret=ephemeral
"@ | Set-Content -Path $MetaFile -Encoding ASCII

$apiOut = Join-Path $LogDir "api.out.log"
$apiErr = Join-Path $LogDir "api.err.log"
$webOut = Join-Path $LogDir "web.out.log"
$webErr = Join-Path $LogDir "web.err.log"

function Quote-StandArg([string]$Value) {
  if ($Value -match '[\s"]') { return '"' + ($Value -replace '"', '\"') + '"' }
  return $Value
}

$NpmCmd = Join-Path ${env:ProgramFiles} "nodejs\npm.cmd"
if (-not (Test-Path $NpmCmd)) { throw "Нет npm.cmd: $NpmCmd" }

$apiProc = Start-Process -FilePath $Uvicorn -ArgumentList @(
  "app.main:app",
  "--app-dir", (Quote-StandArg $ApiDir),
  "--host", "0.0.0.0",
  "--port", "$ApiPort",
  "--ssl-certfile", (Quote-StandArg $ServerCert),
  "--ssl-keyfile", (Quote-StandArg $ServerKey)
) -WorkingDirectory $ApiDir -PassThru -WindowStyle Hidden -RedirectStandardOutput $apiOut -RedirectStandardError $apiErr

$env:NEXT_PUBLIC_API_BASE_URL = $ApiLan
$WebEnvFile = Join-Path $WebDir ".env.development.local"
@(
  "NEXT_PUBLIC_API_BASE_URL=$ApiLan"
  "NEXT_PUBLIC_APP_NAME=MyWave Event App"
) | Set-Content -Path $WebEnvFile -Encoding ASCII

$webProc = Start-Process -FilePath $NpmCmd -ArgumentList @(
  "--prefix", (Quote-StandArg $WebDir),
  "run", "dev", "--",
  "--hostname", "0.0.0.0",
  "--port", "$WebPort",
  "--experimental-https",
  "--experimental-https-key", (Quote-StandArg $ServerKey),
  "--experimental-https-cert", (Quote-StandArg $ServerCert),
  "--experimental-https-ca", (Quote-StandArg $CaCert)
) -WorkingDirectory $WebDir -PassThru -WindowStyle Hidden -RedirectStandardOutput $webOut -RedirectStandardError $webErr

@"
api_pid=$($apiProc.Id)
web_pid=$($webProc.Id)
stand_dir=$StandDirFull
"@ | Set-Content -Path $PidFile -Encoding ASCII

function Wait-Https([string]$Url, [int]$Seconds) {
  $deadline = (Get-Date).AddSeconds($Seconds)
  $py = @"
import ssl, sys, urllib.request
ctx = ssl.create_default_context(cafile=sys.argv[1])
urllib.request.urlopen(sys.argv[2], context=ctx, timeout=5).read()
"@
  while ((Get-Date) -lt $deadline) {
    $prevEap = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    & $VenvPython -c $py $CaCert $Url 1>$null 2>$null
    $ok = ($LASTEXITCODE -eq 0)
    $ErrorActionPreference = $prevEap
    if ($ok) { return $true }
    Start-Sleep -Seconds 2
  }
  return $false
}

if (-not (Wait-Https "$ApiLocal/health" 60)) {
  throw "API не поднялся. Смотрите $apiErr"
}
if (-not (Wait-Https $WebLocal 300)) {
  throw "Web не поднялся. Смотрите $webErr"
}

if (-not $SkipSeed) {
  $env:DATABASE_URL = "sqlite:///$($DbPath.Replace('\','/'))"
  $env:DATA_DIR = $DataDir
  & $VenvPython "$Root\scripts\champ01_prepare_stand.py" --api $ApiLocal --web $WebLocal --ca $CaCert
  if ($LASTEXITCODE -ne 0) { throw "Seed стенда не удался." }
}

Write-Host ""
Write-Host "CHAMP-02 HTTPS stand готов. Только локальная сеть, порты наружу не открывать."
Write-Host "SHA: $HeadSha"
Write-Host "StandDir: $StandDirFull"
Write-Host "DB: $DbPath"
Write-Host "CA для телефона: $CaCert"
Write-Host "PC web:  $WebLocal"
Write-Host "PC API:  $ApiLocal/health"
Write-Host "Phone web: $WebLan"
Write-Host "Phone API: $ApiLan/health"
Write-Host "Организатор: +79001000001"
Write-Host "Судья 1: +79001000002"
Write-Host "Судья 2: +79001000003"
Write-Host "OTP только в $DataDir\mail_outbox"
Write-Host "SECRET_KEY: эфемерный, записан только в локальный каталог стенда, в отчёт не печатать."
Write-Host "Логи: $LogDir"
Write-Host "Остановка: Stop-Process -Id $($apiProc.Id),$($webProc.Id)"
Write-Host "Xiaomi: установите CA, откройте $WebLan , не отключайте проверку сертификата в браузере."
Write-Host "После приёмки удалите тестовый CA с ПК и телефона."
