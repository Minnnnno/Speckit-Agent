# One-time setup for Spec Kit intake. Safe to run again.
# Needs: Python 3.11+, Node 18+, Claude Code (signed in) and a SIT Canvas checkout.
# Needs the Spec Kit CLI (specify) only if engine\template is missing.
param(
  [string]$Specify = $(if ($env:SPECIFY_BIN) { $env:SPECIFY_BIN } elseif (Get-Command specify -ErrorAction SilentlyContinue) { 'specify' } else { 'C:\Work\intake-test\.tools\uv-bin\specify.exe' }),
  [string]$SitCanvas = $(if ($env:SIT_CANVAS) { $env:SIT_CANVAS } else { 'C:\Work\SIT-Canvas' })
)
$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
. (Join-Path $root 'scripts\tools.ps1')
Add-NodeToPath
$env:PYTHONIOENCODING = 'utf-8'
$template = Join-Path $root 'engine\template'

if (-not (Test-Path (Join-Path $template '.specify'))) {
  Write-Host 'Creating the Spec Kit template project'
  New-Item -ItemType Directory -Force $template | Out-Null
  Push-Location $template
  & $Specify init --here --force --integration claude --script ps --non-interactive
  Pop-Location
}

# Project rules are kept out of the repo. Start from the example if there are none yet.
$rules = Join-Path $template '.specify\memory\constitution.md'
if (-not (Test-Path $rules)) { Copy-Item (Join-Path $root 'engine\constitution.example.md') $rules }

Push-Location $template
$installed = Get-Content .specify\extensions.yml -Raw
if ($installed -notmatch '- assess') { Write-Host 'Installing the assess extension'; & $Specify extension add assess }
if ($installed -notmatch '- intake-interview') { Write-Host 'Installing the intake-interview extension'; & $Specify extension add --dev (Join-Path $root 'extensions\intake-interview') }
if ($installed -notmatch '- intake-outputs') { Write-Host 'Installing the intake-outputs extension'; & $Specify extension add --dev (Join-Path $root 'extensions\intake-outputs') }
Pop-Location
& (Find-Python) (Join-Path $root 'scripts\install_extension.py') intake-interview intake-outputs

if (-not (Test-Path (Join-Path $SitCanvas 'node_modules\esbuild'))) {
  Write-Host 'Installing the SIT Canvas packages'
  Push-Location $SitCanvas; npm install --no-audit --no-fund; Pop-Location
}
if (-not (Test-Path (Join-Path $SitCanvas 'react\dist\sit-canvas.css'))) {
  Write-Host 'Building the SIT Canvas stylesheet'
  Push-Location $SitCanvas; npm run build:css --workspace react; Pop-Location
}
node (Join-Path $root 'scripts\get-swagger-ui.mjs')
node (Join-Path $root 'scripts\get-echarts.mjs')
Write-Host 'Building the interface'
$env:SIT_CANVAS = $SitCanvas
node (Join-Path $root 'ui\build.mjs')
New-Item -ItemType Directory -Force (Join-Path $root 'sessions') | Out-Null
& (Join-Path $root 'scripts\get-whisper.ps1')
Write-Host 'Setup finished. Run .\start.ps1'
