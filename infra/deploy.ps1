<#
.SYNOPSIS
  Deploys the help desk demo to Azure Container Apps. Safe to run again.

.DESCRIPTION
  First run: creates the resource group, the identity and the Key Vault, then stops and prints the command
  with which you enter the Claude key yourself. Second run: starts the app and prints its address.

.EXAMPLE
  ./infra/deploy.ps1 -Image ghcr.io/<owner>/helpdesk-rag-demo:<commit>
#>
param(
    [Parameter(Mandatory)] [string] $Image,
    [string] $ResourceGroup = "rg-helpdesk-demo",
    [string] $EnvironmentGroup = "rg-shopassist",
    [string] $EnvironmentName = "cae-shopassist",
    [string] $DailyBudgetUsd = "1.50",
    # Questions per visitor and day. The test run needs more than a visitor gets, see the README.
    [int] $PerDay = 20
)

$ErrorActionPreference = "Stop"

function Invoke-Az {
    $out = az @args
    if ($LASTEXITCODE -ne 0) { throw "az $($args[0..2] -join ' ') failed" }
    return $out
}

function Deploy-Demo([string] $deployApp) {
    $json = Invoke-Az deployment group create -g $ResourceGroup -f "$PSScriptRoot/main.bicep" `
        --parameters image=$Image environmentId=$environmentId deployerObjectId=$me dailyBudgetUsd=$DailyBudgetUsd `
                     perDay=$PerDay deployApp=$deployApp --query properties.outputs -o json
    return ($json -join "`n") | ConvertFrom-Json
}

$environmentId = Invoke-Az containerapp env show -g $EnvironmentGroup -n $EnvironmentName --query id -o tsv
# The app must be in the region of the environment, which can differ from the region of its resource group.
$location = (Invoke-Az containerapp env show -g $EnvironmentGroup -n $EnvironmentName --query location -o tsv) -replace " ", ""
$me = Invoke-Az ad signed-in-user show --query id -o tsv

Write-Host "==> Resource group $ResourceGroup, identity and Key Vault"
Invoke-Az group create -n $ResourceGroup -l $location -o none
$vault = (Deploy-Demo "false").keyVaultName.value

$found = az keyvault secret list --vault-name $vault --query "[?name=='anthropic-api-key'].name" -o tsv
if ($LASTEXITCODE -ne 0) {
    throw "Reading the vault failed. A new permission needs a few minutes, then run the script again."
}
if (-not $found) {
    Write-Host ""
    Write-Host "Enter the Claude key yourself with this command, then run the script again:" -ForegroundColor Yellow
    Write-Host "./infra/set-key.ps1 -VaultName $vault"
    exit 1
}

Write-Host "==> App"
$url = (Deploy-Demo "true").appUrl.value
Write-Host "Address: $url" -ForegroundColor Green
