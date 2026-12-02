<#
One-line setup for hermes-local-27b. Paste this into PowerShell (Start menu > type PowerShell > Enter):

    irm https://raw.githubusercontent.com/HoboStank/hermes-local-27b/main/setup.ps1 | iex

It checks for the Hermes desktop app, downloads this repo into %USERPROFILE%\hermes-local-27b\installer and runs
install\install.ps1 from it (which asks before downloading anything big). Nothing outside that folder and the
Hermes profile it creates is changed.
#>
$ErrorActionPreference = 'Stop'
$branch = if ($env:HL27B_BRANCH) { $env:HL27B_BRANCH } else { 'main' }
$root = Join-Path $env:USERPROFILE 'hermes-local-27b'
$dir = Join-Path $root 'installer'
Write-Host ''
Write-Host '  hermes-local-27b setup: Mirai + Kintsugi, uncensored 27B models with vision, inside Hermes' -ForegroundColor Cyan
Write-Host ''

if (-not (Get-Command hermes -ErrorAction SilentlyContinue)) {
    Write-Host '  The Hermes desktop app is needed first, and it was not found on this PC.' -ForegroundColor Yellow
    Write-Host '  Install it from https://github.com/NousResearch/hermes-agent (opening it now),'
    Write-Host '  open it once, then close this window and paste the setup line again.'
    Start-Process 'https://github.com/NousResearch/hermes-agent'
    return
}
if (-not (Get-Command nvidia-smi -ErrorAction SilentlyContinue)) {
    Write-Host '  No NVIDIA graphics card found (nvidia-smi is missing). These models need one with 12 GB or more.' -ForegroundColor Yellow
    return
}

New-Item -ItemType Directory -Force $root | Out-Null
$zip = Join-Path $root 'installer.zip'
Write-Host "  Downloading the installer ($branch)..."
& curl.exe -L --fail -s -S -o $zip "https://github.com/HoboStank/hermes-local-27b/archive/refs/heads/$branch.zip"
if ($LASTEXITCODE -ne 0) { Write-Host '  Download failed. Check the internet connection and try again.' -ForegroundColor Red; return }
$tmp = Join-Path $root ('installer-' + (Get-Date -Format 'yyyyMMddHHmmss'))
New-Item -ItemType Directory -Force $tmp | Out-Null
& tar.exe -xf $zip -C $tmp      # not Expand-Archive: it breaks in Windows PowerShell started from PowerShell 7
if ($LASTEXITCODE -ne 0) { Write-Host '  Could not unzip the installer.' -ForegroundColor Red; return }
$src = Get-ChildItem $tmp -Directory | Select-Object -First 1
# Keep the previous copy instead of deleting it (renamed with its date).
if (Test-Path $dir) { Rename-Item $dir ("installer-old-" + (Get-Date -Format 'yyyyMMddHHmmss')) }
Move-Item $src.FullName $dir -Force
Remove-Item $tmp -Force -ErrorAction SilentlyContinue      # now-empty unzip folder
# Run the installer in Windows PowerShell with its own module path: when this line is pasted into PowerShell 7,
# the inherited path would make 5.1 load 7's modules.
$env:PSModulePath = [Environment]::GetEnvironmentVariable('PSModulePath', 'Machine')
& powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $dir 'install\install.ps1') -InstallDir $root
