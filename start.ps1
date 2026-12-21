# Starts the web app on http://127.0.0.1:8765 and opens it in the browser. If Windows blocks this script, use start.cmd.
# Uses Sonnet 5.5 by default (about half the cost of Opus in testing). Set INTAKE_MODEL to change it.
$root = $PSScriptRoot
. (Join-Path $root 'scripts\tools.ps1')
if (-not (Test-Path (Join-Path $root 'ui\dist\api-docs.html'))) { & (Join-Path $root 'setup.ps1') }
if (-not $env:INTAKE_MODEL) { $env:INTAKE_MODEL = 'claude-sonnet-5-5' }
Start-Process 'http://127.0.0.1:8765'
& (Find-Python) (Join-Path $root 'server\app.py')
