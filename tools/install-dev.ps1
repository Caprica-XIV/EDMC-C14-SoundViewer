# Copie le plugin (et le serveur compilé s'il existe) dans le dossier de plugins EDMC, pour tester.
# Usage : .\tools\install-dev.ps1 [-ServerExe ..\C14-webservice\dist\C14-webservice.exe]
param(
    [string]$ServerExe = (Join-Path $PSScriptRoot "..\..\C14-webservice\dist\C14-webservice.exe")
)
$ErrorActionPreference = "Stop"
if (Get-Process EDMarketConnector -ErrorAction SilentlyContinue) { throw "Fermer EDMC avant d'installer." }
$src = Join-Path $PSScriptRoot "..\EDMC_C14_SoundViewer"
$dst = Join-Path $env:LOCALAPPDATA "EDMarketConnector\plugins\EDMC_C14_SoundViewer"
robocopy $src $dst /MIR /XD __pycache__ bin /NFL /NDL /NJH /NJS | Out-Null
if ($LASTEXITCODE -ge 8) { throw "échec de la copie (robocopy $LASTEXITCODE)" }
if (Test-Path $ServerExe) {
    New-Item -ItemType Directory -Force (Join-Path $dst "bin") | Out-Null
    Copy-Item $ServerExe (Join-Path $dst "bin") -Force
    Write-Host "Serveur copié : $ServerExe"
} else {
    Write-Warning "Serveur introuvable ($ServerExe) : compiler C14-webservice avec build.ps1"
}
Write-Host "Plugin installé dans $dst"
