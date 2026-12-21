# Finds Python and Node.js. Used by start.ps1 and setup.ps1.

function Find-Python {
  # Windows puts a "python" in WindowsApps that only opens the Microsoft Store, so skip it.
  $found = @(Get-Command python -All -ErrorAction SilentlyContinue | Where-Object { $_.Source -notlike '*\WindowsApps\*' } | ForEach-Object { $_.Source })
  $found += "$env:LOCALAPPDATA\Python\bin\python.exe"
  foreach ($p in $found) { if (Test-Path $p) { return $p } }
  throw 'Python 3.11 or newer was not found. Install it from python.org.'
}

function Add-NodeToPath {
  if (Get-Command node -ErrorAction SilentlyContinue) { return }
  $tools = Join-Path (Split-Path (Split-Path $PSScriptRoot -Parent) -Parent | Split-Path -Parent) 'tools'
  $node = Get-ChildItem $tools -Directory -Filter 'node-v*' -ErrorAction SilentlyContinue | Sort-Object Name | Select-Object -Last 1
  if (-not $node) { throw 'Node.js 18 or newer was not found. Install it from nodejs.org.' }
  $env:Path = "$($node.FullName);$env:Path"
}
