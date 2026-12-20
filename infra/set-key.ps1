<#
.SYNOPSIS
  Puts the Claude API key in the Key Vault of the demo. Run it yourself and paste the key when it asks.

.DESCRIPTION
  The key is not shown, does not enter the command history and is not passed as a command argument. It is in a temporary
  file of your Windows account for the moment the upload takes, then the file is deleted.

.EXAMPLE
  ./infra/set-key.ps1 -VaultName kv-helpdesk-abcd1234
#>
param([Parameter(Mandatory)] [string] $VaultName)

$ErrorActionPreference = "Stop"

$secure = Read-Host "Claude API key (paste with a right click)" -AsSecureString
$key = [Net.NetworkCredential]::new("", $secure).Password.Trim()
if ($key -notmatch '^sk-ant-[\w-]{20,}$') {
    throw "This does not look like a Claude API key, nothing was saved. Paste with a right click, Ctrl+V may not work here."
}

$file = [IO.Path]::GetTempFileName()
try {
    [IO.File]::WriteAllText($file, $key)
    az keyvault secret set --vault-name $VaultName --name anthropic-api-key --file $file --encoding utf-8 -o none
    if ($LASTEXITCODE -ne 0) { throw "The key was not saved. A new permission needs a few minutes, then try again." }
} finally {
    Remove-Item $file -Force
}
Write-Host "The key is saved in $VaultName." -ForegroundColor Green
