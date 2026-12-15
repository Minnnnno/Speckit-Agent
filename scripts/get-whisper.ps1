# Downloads whisper.cpp (speech to text) and one model to engine\whisper. Safe to run again.
# Only the computer that runs the server needs this. People using the web app download nothing.
param([ValidateSet('small', 'large-v3-turbo-q5_0')][string]$Model = 'small')
$ErrorActionPreference = 'Stop'
$dir = Join-Path (Split-Path $PSScriptRoot -Parent) 'engine\whisper'
$release = 'b5907'
$models = @{
  'small'               = '1be3a9b2063867b937e64e2ec7483364a79917e157fa98c5d94b5c1fffea987b'
  'large-v3-turbo-q5_0' = '394221709cd5ad1f40c46e6031ca61bce88931e6e088c188294c6d5a55ffa7e2'
}

function Get-Verified([string]$Url, [string]$Path, [string]$Sha256) {
  # Download to .part and rename only after the hash matches, so a broken download is never used.
  $part = "$Path.part"
  curl.exe --fail --location --silent --show-error --retry 3 --output $part $Url
  if ($LASTEXITCODE -ne 0) { throw "Download failed: $Url" }
  $actual = (Get-FileHash $part -Algorithm SHA256).Hash
  if ($actual -ne $Sha256) { Remove-Item $part; throw "The download does not match its expected SHA-256: $Url" }
  Move-Item -Force $part $Path
}

New-Item -ItemType Directory -Force $dir | Out-Null
if (-not (Get-ChildItem $dir -Recurse -Filter whisper-server.exe)) {
  Write-Host "Downloading whisper.cpp $release (9 MB)"
  $zip = Join-Path $dir 'whisper.zip'
  Get-Verified "https://github.com/ggml-org/whisper.cpp/releases/download/$release/whisper-bin-x64.zip" $zip 'ecca07b277d943e9b9f4712856a144b857271a6b333104e511e1988e80db582b'
  Expand-Archive -Force $zip (Join-Path $dir 'bin')
  Remove-Item $zip
}
$file = Join-Path $dir "ggml-$Model.bin"
if (-not (Test-Path $file)) {
  Write-Host "Downloading the speech model '$Model' (about 500 MB)"
  Get-Verified "https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-$Model.bin" $file $models[$Model]
}
Write-Host 'Speech to text is ready'
