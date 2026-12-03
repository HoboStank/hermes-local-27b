<#
AMD test report for hermes-local-27b (AMD support is EXPERIMENTAL: these reports are how it gets tested).

  powershell -ExecutionPolicy Bypass -File tests\amd_report.ps1 [-InstallDir <folder>] [-HermesProfile local-27b] [-NoChat]

What it does (about 2-5 minutes; it changes nothing):
  1. Lists the AMD card(s), the AMD driver and the Windows version.
  2. Runs Cary Palmer's AMD launcher in dry-run mode (it starts nothing): the card it picks and the window that fits now.
  3. One test chat with "Kintsugi (local)" and one with "Kintsugi (local, uncensored)" (skip with -NoChat), the server's
     speed (if Python is installed), and the plugin's plan line and any GPU errors from the server log.
  4. Prints the report, saves it in <install folder>\logs\, copies it to the clipboard and opens a new GitHub issue
     with the AMD test template: paste it there.
The report has no user name, computer name or folder path (they are replaced by placeholders).
#>
param([string]$InstallDir = (Join-Path $env:USERPROFILE 'hermes-local-27b'), [string]$HermesProfile = 'local-27b',
      [switch]$NoChat, [switch]$NoOpen)
$ErrorActionPreference = 'Continue'
$lines = New-Object Collections.Generic.List[string]
function Add($m) { $lines.Add("$m"); Write-Host $m }
function Clean($t) {
    foreach ($p in @(@($InstallDir, '<install>'), @($env:USERPROFILE, '%USERPROFILE%'),@($env:COMPUTERNAME, '<pc>'), @($env:USERNAME, '<user>'))) {
        if ($p[0]) { $t = $t -replace [regex]::Escape($p[0]), $p[1] }
    }
    $t
}

Add '==== hermes-local-27b AMD test report ===='
Add "date      $(Get-Date -Format 'yyyy-MM-dd HH:mm')"
$os = Get-CimInstance Win32_OperatingSystem -ErrorAction SilentlyContinue
Add "windows   $($os.Caption) $($os.Version)"
foreach ($v in @(Get-CimInstance Win32_VideoController -ErrorAction SilentlyContinue)) {
    Add "adapter   $($v.Name) | driver $($v.DriverVersion) | $(if ($v.PNPDeviceID -match 'VEN_1002&DEV_([0-9A-F]{4})') { "AMD 1002:$($Matches[1])" } else { 'not AMD' }) | display $(if ($v.CurrentHorizontalResolution) { "$($v.CurrentHorizontalResolution)x$($v.CurrentVerticalResolution)" } else { 'none' })"
}
Add "ram       $([math]::Round((Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory / 1GB)) GB"
$hv = (& hermes --version 2>$null | Select-Object -First 1); Add "hermes    $hv"
$repo = Split-Path $PSScriptRoot -Parent
$ver = if (Test-Path (Join-Path $repo 'setup.ps1')) { (Select-String -Path (Join-Path $repo 'setup.ps1') -Pattern "^\`$release = '(.*)'").Matches.Groups[1].Value } else { '?' }
Add "installer $ver ($(Split-Path $repo -Leaf))"

$launch = Join-Path $InstallDir 'kintsugi-launch.json'
if (-not (Test-Path $launch)) { Add "STOP      no kintsugi-launch.json in the install folder: run the installer first (or pass -InstallDir)" }
else {
    $j = Get-Content $launch -Raw | ConvertFrom-Json
    $bin = $j.binary.Replace('{root}', $InstallDir).Replace('/', '\')
    $bundle = Split-Path (Split-Path $bin -Parent) -Parent
    Add "plan      $(($j.vram_plan | ConvertTo-Json -Compress))"
    if (Test-Path (Join-Path $bundle 'BUILD.txt')) { Get-Content (Join-Path $bundle 'BUILD.txt') | Where-Object { $_ -match '^(release|family|targets|engine|rocm) ' } | ForEach-Object { Add "bundle    $_" } }
    if (Test-Path (Join-Path $bundle 'autotune.txt')) { Add "autotune  $((Get-Content (Join-Path $bundle 'autotune.txt') | Where-Object { $_ -match '=' }) -join ' ')" } else { Add 'autotune  none (the baked set of the family)' }

    # Cary's launcher, dry run: the card and the window it would pick now
    $env:KINTSUGI_MODEL = Join-Path $InstallDir 'kintsugi\models\Kintsugi-27B-12G.gguf'
    $env:KINTSUGI_MMPROJ = Join-Path $InstallDir 'kintsugi\models\mmproj-Qwen3.8-27B-Q8_0.gguf'
    $env:KINTSUGI_LAYER = '0'
    $dry = @(& powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $bundle 'start-server.ps1') -DryRun 2>&1 | ForEach-Object { "$_" })
    Remove-Item env:KINTSUGI_MODEL, env:KINTSUGI_MMPROJ, env:KINTSUGI_LAYER -ErrorAction SilentlyContinue
    $dry | Where-Object { $_ -notmatch '^args ' } | ForEach-Object { Add "dryrun    $_" }

    if (-not $NoChat) {
        foreach ($t in @(@('Kintsugi (local)', 'kintsugi-plain', 'kintsugi-vision'), @('Kintsugi (local, uncensored)', 'kintsugi-local', 'kintsugi-uncensored-vision'))) {
            $t0 = Get-Date
            $out = (& hermes -p $HermesProfile --provider $t[1] -m $t[2] -z 'Answer with only the number: what is 17 times 23?' 2>&1 | Out-String)
            Add ("chat      {0,-5} {1,-28} {2}s  {3}" -f $(if ($out -match '391') { 'PASS' } else { 'FAIL' }), $t[0], [int]((Get-Date) - $t0).TotalSeconds, (($out.Trim() -split "`n")[-1]).Trim())
        }
        $py = Get-Command python -ErrorAction SilentlyContinue
        if ($py) {
            $sp = & python (Join-Path $PSScriptRoot 'speed_test.py') --url "http://127.0.0.1:$($j.port)" --label kintsugi-amd --key-file (Join-Path $InstallDir 'state\api-key.txt') 2>&1 | Select-Object -Last 1
            Add "speed     $sp"
        } else { Add 'speed     skipped (no python on PATH)' }
    }
    $log = Join-Path $InstallDir 'logs\kintsugi-server.log'
    if (Test-Path $log) {
        $tail = Get-Content $log -Tail 4000
        $plan = @($tail | Where-Object { $_ -match '^vram plan:' }) | Select-Object -Last 1
        Add "server    $plan"
        @($tail | Where-Object { $_ -match '(?i)out of memory|hipError|ROCm error|HSA_STATUS|invalid device function|NO_DEVICE_CODE|failed to|exception' }) | Select-Object -Last 8 | ForEach-Object { Add "error     $_" }
        @($tail | Where-Object { $_ -match 'control.vector|cvec|loaded .*vector' }) | Select-Object -Last 2 | ForEach-Object { Add "vector    $_" }
    } else { Add 'server    no server log yet' }
}
Add '==== end of report ===='

$text = Clean ($lines -join "`r`n")
$file = Join-Path $InstallDir ("logs\amd-report-" + (Get-Date -Format 'yyyyMMdd-HHmmss') + '.txt')
New-Item -ItemType Directory -Force (Split-Path $file) | Out-Null
[IO.File]::WriteAllText($file, $text)
try { Set-Clipboard -Value $text; $clip = 'copied to the clipboard' } catch { $clip = 'not copied (copy it from the file)' }
Write-Host ''
Write-Host "Saved: $file ($clip)." -ForegroundColor Cyan
Write-Host 'Please paste it into a new issue: https://github.com/HoboStank/hermes-local-27b/issues/new?template=amd-test.md' -ForegroundColor Cyan
if (-not $NoOpen) { Start-Process 'https://github.com/HoboStank/hermes-local-27b/issues/new?template=amd-test.md' }
