<#
Switches the cloud app's agents from Claude through Azure AI Foundry to an Anthropic API key. It asks for the key
without showing it and stores it only as an Azure secret. Run it again to change the key. To go back to Azure, run
deploy.ps1 after deleting the Foundry resource, or set the CLAUDE_CODE_USE_FOUNDRY settings again.
#>
param()
$ErrorActionPreference = "Continue"  # exit codes are checked
$az = (Get-Command az -ErrorAction SilentlyContinue).Source
if (-not $az) { $az = "C:\Program Files\Microsoft SDKs\Azure\CLI2\wbin\az.cmd" }
$state = Get-Content (Join-Path (Split-Path $PSScriptRoot -Parent) "data\cloud.json") -Raw | ConvertFrom-Json   # written by deploy.ps1
$Subscription, $ResourceGroup = $state.subscription, $state.resourcegroup

$secure = Read-Host "Anthropic API key (it is not shown)" -AsSecureString
$key = [Runtime.InteropServices.Marshal]::PtrToStringBSTR([Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure))
if ($key -notmatch '^sk-ant-[A-Za-z0-9_-]{20,}$') { throw "That does not look like an Anthropic API key (it starts with sk-ant-)." }

& $az account set --subscription $Subscription
& $az containerapp secret set -n $state.app -g $ResourceGroup --secrets "anthropic-api-key=$key" -o none
if ($LASTEXITCODE) { throw "Could not save the key." }
& $az containerapp update -n $state.app -g $ResourceGroup -o none `
    --remove-env-vars CLAUDE_CODE_USE_FOUNDRY ANTHROPIC_FOUNDRY_RESOURCE ANTHROPIC_FOUNDRY_API_KEY `
    --set-env-vars "ANTHROPIC_API_KEY=secretref:anthropic-api-key"
if ($LASTEXITCODE) { throw "Saved the key, but could not switch the app to it." }
Write-Host "Saved. The app restarts with the key; the next agent run uses it."
