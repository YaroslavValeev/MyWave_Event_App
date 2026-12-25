#Requires -Version 5.1
<#
.SYNOPSIS
  Isolated CHAMP-01 acceptance stand: separate SQLite, synthetic event, local API+Web.
.NOTES
  Does not deploy. Does not use staging/production DB.
#>
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
$ApiDir = Join-Path $Root "services\api"
$WebDir = Join-Path $Root "apps\web"
$VenvPython = "C:\tmp\mw_event_api_venv\Scripts\python.exe"
$StandDir = "C:\tmp\champ01_stand"
$DbPath = Join-Path $StandDir "champ01.db"
$DataDir = Join-Path $StandDir "data"

New-Item -ItemType Directory -Force -Path $StandDir, $DataDir | Out-Null

$env:APP_ENV = "development"
$env:DATABASE_URL = "sqlite:///$($DbPath.Replace('\','/'))"
$env:DATA_DIR = $DataDir
$env:SECRET_KEY = "champ01-local-acceptance-not-for-production"
$env:CORS_ORIGINS = "http://127.0.0.1:3000"

Write-Host "CHAMP-01 stand DB: $DbPath"
Write-Host "Start API in this shell after the script prints URLs, or run uvicorn separately."
Write-Host "API:  C:\tmp\mw_event_api_venv\Scripts\uvicorn.exe app.main:app --app-dir `"$ApiDir`" --host 127.0.0.1 --port 8010"
Write-Host "Web:  npm --prefix `"$WebDir`" run dev -- --hostname 127.0.0.1 --port 3000"
Write-Host "Seed: $VenvPython `"$Root\scripts\champ01_prepare_stand.py`" --api http://127.0.0.1:8010"
