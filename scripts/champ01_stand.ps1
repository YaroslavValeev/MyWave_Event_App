#Requires -Version 5.1
<#
.SYNOPSIS
  One-command isolated CHAMP-01 HTTPS stand: copy SQLite, local CA, API + Web.
.NOTES
  Does not deploy. Does not use staging/production DB.
  Does not open router ports. Local Wi-Fi only.
#>
param(
  [int]$ApiPort = 8011,
  [int]$WebPort = 3002,
  [switch]$SkipSeed
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
$ApiDir = Join-Path $Root "services\api"
$WebDir = Join-Path $Root "apps\web"
$VenvPython = "C:\tmp\mw_event_api_venv\Scripts\python.exe"
$Uvicorn = "C:\tmp\mw_event_api_venv\Scripts\uvicorn.exe"
$StandDir = "C:\tmp\champ01_stand"
$DbPath = Join-Path $StandDir "champ01.db"
$DataDir = Join-Path $StandDir "data"
$CertDir = Join-Path $StandDir "certs"
$LogDir = Join-Path $StandDir "logs"
$PidFile = Join-Path $StandDir "stand.pids"

if (-not (Test-Path $VenvPython)) {
  throw "Нет Python venv: $VenvPython"
}
if (-not (Test-Path $Uvicorn)) {
  throw "Нет uvicorn: $Uvicorn"
}

New-Item -ItemType Directory -Force -Path $StandDir, $DataDir, $CertDir, $LogDir | Out-Null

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
  throw "Порт API $ApiPort занят. Остановите прежний стенд или задайте -ApiPort."
}
if (-not (Test-PortFree $WebPort)) {
  throw "Порт Web $WebPort занят. Остановите прежний стенд или задайте -WebPort."
}

$LanIp = Get-StandLanIp
$ApiLocal = "https://127.0.0.1:$ApiPort"
$WebLocal = "https://127.0.0.1:$WebPort"
$ApiLan = "https://${LanIp}:$ApiPort"
$WebLan = "https://${LanIp}:$WebPort"

$certArgs = @("$Root\scripts\champ01_make_local_certs.py", "--out-dir", $CertDir, "--ip", "127.0.0.1", "--ip", $LanIp)
& $VenvPython @certArgs
if ($LASTEXITCODE -ne 0) { throw "Не удалось выпустить локальный сертификат стенда." }

$CaCert = Join-Path $CertDir "ca-cert.pem"
$ServerCert = Join-Path $CertDir "server-cert.pem"
$ServerKey = Join-Path $CertDir "server-key.pem"

# Isolated copy DB: recreate only the stand file, never staging/production.
if (Test-Path $DbPath) { Remove-Item $DbPath -Force }

$cors = @(
  $WebLocal,
  "https://localhost:$WebPort",
  $WebLan
) | Select-Object -Unique

$env:APP_ENV = "development"
$env:DATABASE_URL = "sqlite:///$($DbPath.Replace('\','/'))"
$env:DATA_DIR = $DataDir
$env:SECRET_KEY = "champ01-local-acceptance-not-for-production"
$env:CORS_ORIGINS = ($cors -join ",")
$env:PUBLIC_WEB_URL = $WebLan
$env:API_PUBLIC_URL = $ApiLan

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
Write-Host "CHAMP-01 HTTPS stand готов. Только локальная сеть, порты наружу не открывать."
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
Write-Host "Логи: $LogDir"
Write-Host "Остановка: Stop-Process -Id $($apiProc.Id),$($webProc.Id)"
Write-Host "Xiaomi: установите CA, откройте $WebLan , не отключайте проверку сертификата в браузере."
