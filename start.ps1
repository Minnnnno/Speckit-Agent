# Starts the web app on http://127.0.0.1:8765 and opens it in the browser.
# Uses Sonnet 5.5 by default (about half the cost of Opus in testing). Set INTAKE_MODEL to change it.
$root = $PSScriptRoot
if (-not (Test-Path (Join-Path $root 'ui\dist\index.html'))) { & (Join-Path $root 'setup.ps1') }
if (-not $env:INTAKE_MODEL) { $env:INTAKE_MODEL = 'claude-sonnet-5-5' }
Start-Process 'http://127.0.0.1:8765'
python (Join-Path $root 'server\app.py')
