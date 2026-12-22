<#
Puts the Software Factory app on Azure Container Apps, or updates it.

  .\cloud\deploy.ps1                 # first time: makes everything; later: builds and rolls out the new code
  .\cloud\set-key.ps1                # only to use an Anthropic API key instead of Claude through Azure

What it makes, in one resource group (cost for a proof of concept: a few dollars a month):
  - a container registry (Basic), with the app's image, built in Azure so Docker is not needed here;
  - a storage account with one file share, where projects and accounts are kept;
  - a Container Apps environment and the app: 1 vCPU, 2 GiB, HTTPS, scales to zero after an hour with no visits,
    never more than one copy (the app keeps running agents in memory);
  - an Azure AI Foundry resource with Claude (Sonnet for the agents, Haiku for small tasks), billed to the subscription.
Needs the Azure CLI, signed in (az login), with Contributor on the resource group. Run it from the repository folder.
#>
param(
    # Needed the first time; later they are read from data\cloud.json.
    [string]$Subscription,
    [string]$ResourceGroup,
    [string]$Location = "southeastasia",
    [string]$Name = "software-factory",
    [string]$SitCanvas = "C:\Work\SIT-Canvas",
    # Claude through Azure AI Foundry, billed to the subscription. Claude is not offered in Southeast Asia.
    [string]$FoundryLocation = "eastus2",
    [string]$Model = "claude-sonnet-5-6",
    [string]$SmallModel = "claude-haiku-5-5",
    [string]$Organisation = "Singapore Institute of Technology"
)
# Not "Stop": in Windows PowerShell, the Azure CLI's warnings on stderr would then end the script. Exit codes are checked instead.
$ErrorActionPreference = "Continue"
$root = Split-Path $PSScriptRoot -Parent
$az = (Get-Command az -ErrorAction SilentlyContinue).Source
if (-not $az) { $az = "C:\Program Files\Microsoft SDKs\Azure\CLI2\wbin\az.cmd" }
function Az { $out = & $az @args; if ($LASTEXITCODE) { throw "az $($args[0..2] -join ' ') failed" }; $out }

$stateFile = Join-Path $root "data\cloud.json"   # names only, no secrets; data\ is not in git
$state = if (Test-Path $stateFile) { Get-Content $stateFile -Raw | ConvertFrom-Json } else {
    $suffix = -join ((48..57) + (97..102) | Get-Random -Count 6 | ForEach-Object { [char]$_ })
    [pscustomobject]@{ registry = "sfintake$suffix"; storage = "sfintake$suffix"; share = "intake"; environment = "$Name-env"; app = $Name }
}
foreach ($k in "Subscription", "ResourceGroup") {
    $given = Get-Variable $k -ValueOnly
    if ($given) { $state | Add-Member -NotePropertyName $k.ToLower() -NotePropertyValue $given -Force }
    elseif (-not $state.($k.ToLower())) { throw "The first time, give -Subscription and -ResourceGroup: where the app goes." }
}
$Subscription, $ResourceGroup = $state.subscription, $state.resourcegroup
Az account set --subscription $Subscription | Out-Null
New-Item -ItemType Directory -Force (Split-Path $stateFile) | Out-Null
$state | ConvertTo-Json | Set-Content $stateFile -Encoding utf8

# 1. What goes in the image: the app without projects, accounts, test results or local tools, and SIT Canvas without packages.
$stage = Join-Path ([IO.Path]::GetTempPath()) "sf-image"
if (Test-Path $stage) { Remove-Item -Recurse -Force $stage }
New-Item -ItemType Directory $stage | Out-Null
Copy-Item (Join-Path $PSScriptRoot "Dockerfile") $stage
# Without a .dockerignore, az acr build leaves out what .gitignore lists, such as the built UI. What to leave out is chosen above instead.
Set-Content (Join-Path $stage ".dockerignore") "# nothing: the folder is already only what the image needs" -Encoding ascii
robocopy $root (Join-Path $stage "app") /E /NFL /NDL /NJH /NJS /NP `
    /XD sessions data findings node_modules __pycache__ .git .cache whisper example cloud `
    /XF FINDINGS.md .env *.pyc | Out-Null
robocopy $SitCanvas (Join-Path $stage "sit-canvas") /E /NFL /NDL /NJH /NJS /NP /XD node_modules .git | Out-Null
if (-not (Test-Path (Join-Path $stage "app\ui\dist\app.js"))) { throw "Build the UI first: node ui\build.mjs" }

# 2. The registry, and the image built in Azure.
if (-not (& $az acr show -n $state.registry -g $ResourceGroup --query name -o tsv 2>$null)) {
    Write-Host "Making the container registry $($state.registry)"
    Az acr create -n $state.registry -g $ResourceGroup -l $Location --sku Basic --admin-enabled true -o none
}
$tag = Get-Date -Format "yyyyMMdd-HHmmss"
$image = "$($state.registry).azurecr.io/software-factory:$tag"
Write-Host "Building the image in Azure (5 to 10 minutes)"
Az acr build -r $state.registry -t "software-factory:$tag" $stage --no-logs -o none
Remove-Item -Recurse -Force $stage

# 3. Storage for projects and accounts.
if (-not (& $az storage account show -n $state.storage -g $ResourceGroup --query name -o tsv 2>$null)) {
    Write-Host "Making the storage account $($state.storage)"
    Az storage account create -n $state.storage -g $ResourceGroup -l $Location --sku Standard_LRS --kind StorageV2 `
        --min-tls-version TLS1_2 --allow-blob-public-access false -o none
}
$key = Az storage account keys list -n $state.storage -g $ResourceGroup --query "[0].value" -o tsv
if (-not (& $az storage share-rm show --storage-account $state.storage -g $ResourceGroup -n $state.share --query name -o tsv 2>$null)) {
    Az storage share-rm create --storage-account $state.storage -g $ResourceGroup -n $state.share --quota 20 -o none
}

# 4. The Container Apps environment, with the share.
if (-not (& $az containerapp env show -n $state.environment -g $ResourceGroup --query name -o tsv 2>$null)) {
    Write-Host "Making the Container Apps environment (a few minutes)"
    Az containerapp env create -n $state.environment -g $ResourceGroup -l $Location -o none
}
Az containerapp env storage set -n $state.environment -g $ResourceGroup --storage-name intake --azure-file-account-name $state.storage `
    --azure-file-account-key $key --azure-file-share-name $state.share --access-mode ReadWrite -o none

# 5. The app.
$acrUser = Az acr credential show -n $state.registry --query username -o tsv
$acrPass = Az acr credential show -n $state.registry --query "passwords[0].value" -o tsv
if (& $az containerapp show -n $state.app -g $ResourceGroup --query name -o tsv 2>$null) {
    Write-Host "Rolling out the new image"
    Az containerapp update -n $state.app -g $ResourceGroup --image $image -o none
} else {
    Write-Host "Making the app"
    $envId = Az containerapp env show -n $state.environment -g $ResourceGroup --query id -o tsv
    $bytes = New-Object byte[] 32; [Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
    $secretKey = [Convert]::ToBase64String($bytes)   # encrypts people's DevOps tokens; kept only as an Azure secret
    $yaml = @"
location: $Location
type: Microsoft.App/containerApps
properties:
  managedEnvironmentId: $envId
  configuration:
    activeRevisionsMode: Single
    ingress:
      external: true
      targetPort: 8080
      transport: auto
      allowInsecure: false
    registries:
      - server: $($state.registry).azurecr.io
        username: $acrUser
        passwordSecretRef: registry-password
    secrets:
      - name: registry-password
        value: $acrPass
      - name: secret-key
        value: $secretKey
      - name: anthropic-api-key
        value: not-set
  template:
    terminationGracePeriodSeconds: 120
    containers:
      - name: app
        image: $image
        resources:
          cpu: 1.0
          memory: 2Gi
        env:
          - name: INTAKE_MIRROR
            value: /mnt/share
          - name: INTAKE_SECRET_KEY
            secretRef: secret-key
          - name: ANTHROPIC_API_KEY
            secretRef: anthropic-api-key
        volumeMounts:
          - volumeName: share
            mountPath: /mnt/share
    volumes:
      - name: share
        storageName: intake
        storageType: AzureFile
        mountOptions: uid=1000,gid=1000,dir_mode=0700,file_mode=0600,nobrl
    scale:
      minReplicas: 0
      maxReplicas: 1
      cooldownPeriod: 3600
      rules:
        - name: http
          http:
            metadata:
              concurrentRequests: "100"
"@
    $file = Join-Path ([IO.Path]::GetTempPath()) "sf-app.yaml"
    try {
        Set-Content $file $yaml -Encoding utf8
        Az containerapp create -n $state.app -g $ResourceGroup --yaml $file -o none
    } finally {
        Remove-Item $file -ErrorAction SilentlyContinue   # it held the secrets
    }
    $fqdn = Az containerapp show -n $state.app -g $ResourceGroup --query properties.configuration.ingress.fqdn -o tsv
    Az containerapp update -n $state.app -g $ResourceGroup --set-env-vars "INTAKE_PUBLIC_URL=https://$fqdn" -o none
}
# 6. Claude for the agents, through Azure AI Foundry: one resource, the two models, its key as a secret of the app.
$ai = "$($state.registry)-ai"
if (-not (& $az cognitiveservices account show -n $ai -g $ResourceGroup --query name -o tsv 2>$null)) {
    Write-Host "Making the Foundry resource $ai, with $Model and $SmallModel"
    Az cognitiveservices account create -n $ai -g $ResourceGroup -l $FoundryLocation --kind AIServices --sku S0 --custom-domain $ai --yes -o none
    foreach ($m in $Model, $SmallModel) {
        Az cognitiveservices account deployment create -n $ai -g $ResourceGroup --deployment-name $m --model-name $m --model-version 2 `
            --model-format Anthropic --sku-name GlobalStandard --sku-capacity 100 `
            --organization-name $Organisation --industry Education --country SG -o none
    }
    $aiKey = Az cognitiveservices account keys list -n $ai -g $ResourceGroup --query key1 -o tsv
    Az containerapp secret set -n $state.app -g $ResourceGroup --secrets "foundry-key=$aiKey" -o none
    Az containerapp update -n $state.app -g $ResourceGroup --remove-env-vars ANTHROPIC_API_KEY `
        --set-env-vars CLAUDE_CODE_USE_FOUNDRY=1 "ANTHROPIC_FOUNDRY_RESOURCE=$ai" "ANTHROPIC_FOUNDRY_API_KEY=secretref:foundry-key" `
        "ANTHROPIC_MODEL=$Model" "INTAKE_MODEL=$Model" "ANTHROPIC_DEFAULT_SONNET_MODEL=$Model" "ANTHROPIC_DEFAULT_OPUS_MODEL=$Model" `
        "ANTHROPIC_DEFAULT_HAIKU_MODEL=$SmallModel" -o none
}

# Only one copy may run: the newest. Azure can leave the one before it running for a while, so once the newest is
# healthy (not before, or nothing would answer), the others are stopped.
$latest = Az containerapp show -n $state.app -g $ResourceGroup --query properties.latestRevisionName -o tsv
Write-Host "Waiting for $latest to start"
for ($i = 0; $i -lt 60; $i++) {
    $health = & $az containerapp revision show -n $state.app -g $ResourceGroup --revision $latest --query properties.healthState -o tsv 2>$null
    if ($health -eq "Healthy") { break }
    Start-Sleep 10
}
if ($health -ne "Healthy") { throw "$latest did not start. See: az containerapp logs show -n $($state.app) -g $ResourceGroup --revision $latest" }
foreach ($r in (Az containerapp revision list -n $state.app -g $ResourceGroup --query "[?properties.active].name" -o tsv)) {
    if ($r -and $r -ne $latest) { Az containerapp revision deactivate -n $state.app -g $ResourceGroup --revision $r -o none }
}
$fqdn = Az containerapp show -n $state.app -g $ResourceGroup --query properties.configuration.ingress.fqdn -o tsv
Write-Host "The app: https://$fqdn"
