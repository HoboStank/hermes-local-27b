<#
hermes-local-27b installer — sets up "Mirai (local)" and "Kintsugi (local)" in the Hermes desktop app, each also as
an "(local, uncensored)" entry that adds alesha-pro's refusal vector. The plain entry is the profile's default model.

  Double-click Install.cmd, or:
  powershell -ExecutionPolicy Bypass -File install.ps1 [-InstallDir <folder>] [-HermesProfile local-27b] [-Yes]
      [-Models both|kintsugi|mirai] [-MiraiEngineZip <url-or-path> -MiraiEngineSha256 <sha>] [-NoTheme]
      [-ReuseFrom <folder>] [-PortBase 18093] [-NoSmokeTest]

What it does (nothing is deleted; every download is SHA-256 verified):
  1. Checks: Windows x64, an NVIDIA GPU with 12 GB or more, driver >= 580, Hermes >= 0.23 on PATH, free disk
     space. Cards under 32 GB (RTX 5070, 5080, 4070, 3060 12 GB, ...) get "smaller card mode": part of the chat memory sits in
     system RAM, and the plugin sizes it to the card each time a model starts (docs\OTHER-GPUS.md).
  2. Downloads the models (Hugging Face) and Cary Palmer's Kintsugi-27B Windows bundle (GitHub release).
  3. Mirai engine: from -MiraiEngineZip, else built from source if Visual Studio 2022 C++ + CUDA 13 are installed,
     else skipped (Kintsugi still works; see docs\MIRAI-ENGINE.md).
  4. Creates/updates the Hermes profile, installs the provider plugin, makes sure the profile is reachable
     (multi-profile gateway, or the standalone shim when the main gateway can't serve it).
  5. Optional Glacier desktop theme.  6. One test chat per picker entry (plain and uncensored).

AMD Radeon (EXPERIMENTAL, not yet tested on a real AMD card): on a PC without nvidia-smi and with an AMD Radeon RX 7000
/ RX 9000 card (16 GB or more), it installs Kintsugi only (Mirai's engine is CUDA-only), with Cary Palmer's Kintsugi-27B
amd-v1.0 bundle for the card's family (RDNA3 or RDNA4; -AmdFamily to choose it yourself). Cary's own launcher checks
the card in a dry run (it starts nothing) and gives the chat window: on AMD the whole chat stays on the card.
#>
param(
    [string]$InstallDir = (Join-Path $env:USERPROFILE 'hermes-local-27b'),
    [string]$HermesProfile = 'local-27b',
    [ValidateSet('both', 'kintsugi', 'mirai')][string]$Models = 'both',
    [string]$MiraiEngineZip = '',
    [string]$MiraiEngineSha256 = '',
    [string]$ReuseFrom = '',
    [int]$PortBase = 18093,
    [switch]$NoTheme,
    [switch]$NoSmokeTest,
    [switch]$Yes,
    [ValidateSet('', 'rdna3', 'rdna4')][string]$AmdFamily = '',   # AMD only: which of Cary's AMD bundles (default: from the card's name)
    [int]$TestVramMiB = 0      # testing only: install as if the card had this much video memory
)
$ErrorActionPreference = 'Stop'
$Repo = Split-Path $PSScriptRoot -Parent
$HermesHome = if ($env:HERMES_HOME) { $env:HERMES_HOME } else { Join-Path $env:LOCALAPPDATA 'hermes' }
$ProfileHome = if ($HermesProfile -eq 'default') { $HermesHome } else { Join-Path $HermesHome "profiles\$HermesProfile" }
New-Item -ItemType Directory -Force $InstallDir, (Join-Path $InstallDir 'logs') | Out-Null
$Log = Join-Path $InstallDir ("logs\install-" + (Get-Date -Format 'yyyyMMdd-HHmmss') + '.log')
function Say($m, $c = 'Gray') { Write-Host $m -ForegroundColor $c; Add-Content -Path $Log -Value $m -Encoding UTF8 }
# Runs hermes and appends its output to the log as UTF-8 (5.1's *>> would write UTF-16).
function Invoke-HermesLogged { & hermes @args 2>&1 | ForEach-Object { Add-Content -Path $Log -Value "$_" -Encoding UTF8 } }
function Fail($m) { Say "STOP  $m" Red; Say "Log: $Log" Red; exit 1 }
# tar.exe (built into Windows 10/11), not Expand-Archive: that breaks when Windows PowerShell is started from PowerShell 7.
function Expand-Zip($zip, $dest) { New-Item -ItemType Directory -Force $dest | Out-Null; & tar.exe -xf $zip -C $dest; if ($LASTEXITCODE -ne 0) { Fail "could not unzip $zip" } }

# ── pinned downloads (url, sha256, relative destination) ────────────────────────────────────────────────────────
$Files = @(
  @{ m='mirai'; dst='models\Qwen3.8-27B-S-mirai.gguf'; sha='5aa4365c3362983e52ff71d8ec2452c2e2e199e299f91594dc85523aa62a43ce'; gb=11.2
     url='https://huggingface.co/alesha-pro/Qwen3.8-27B-S-mirai-GGUF/resolve/main/Qwen3.8-27B-S-mirai.gguf' },
  @{ m='mirai'; dst='models\mmproj-Qwen3.8-27B-base-f16.gguf'; sha='cb0a71fe9b84af2552fc6260acf8e9773a29d115c683aba01c72a7ac537b212b'; gb=0.93
     url='https://huggingface.co/alesha-pro/Qwen3.8-27B-S-mirai-GGUF/resolve/main/mmproj-Qwen3.8-27B-base-f16.gguf' },
  @{ m='both'; dst='models\Qwen3.8-27B-S-mirai-refusal-direction.gguf'; sha='3f3432d09822864e0bcb4aff27f52ef58424fa92734e352a6abe67c2b570d879'; gb=0.001
     url='https://huggingface.co/alesha-pro/Qwen3.8-27B-S-mirai-GGUF/resolve/main/Qwen3.8-27B-S-mirai-refusal-direction.gguf' },
  @{ m='mirai'; dst='templates\bonsai-template.jinja'; sha='ac4c9d7d9d7cee2ad2293821512633d12deced846a433b30aff0f02d9e3a312c'; gb=0
     url='https://raw.githubusercontent.com/professorpalmer/mirai-s-ada/b50ce0a48e7491454a59fb2b53d8c2709afc9ba0/templates/bonsai-template.jinja' },
  @{ m='kintsugi'; dst='kintsugi\models\Kintsugi-27B-12G.gguf'; sha='0510bae82445dc53dbc7d0d842d8b7e146b8eafce0837e39b157d411e48c8a74'; gb=10.5
     url='https://huggingface.co/CaryPalmer/Kintsugi-27B/resolve/main/Kintsugi-27B-12G.gguf' },
  @{ m='kintsugi'; dst='kintsugi\models\mmproj-Qwen3.8-27B-Q8_0.gguf'; sha='2e968a6af97ce35d8971890b257b9b7edabf20ad91450501fa53162a19ee33eb'; gb=0.63
     url='https://huggingface.co/ggml-org/Qwen3.8-27B-GGUF/resolve/cc54a8a3955ee1a099011952d0ef2eab24a7eab3/mmproj-Qwen3.8-27B-Q8_0.gguf' },
  # Child-safety guard (always installed, for every entry): NVIDIA's Nemotron 3.5 Content Safety (4B) as the judge, run on the CPU by the
  # official CPU-only llama.cpp build (the GPU keeps the 27B). See SAFETY.md.
  @{ m='both'; dst='guard\models\Nemotron-3.5-Content-Safety.Q4_K_M.gguf'; sha='c8a65e9ef2f8d7a20b0ffe9df6d5cd73767ae0bc9a6953acc8239dd0c929e52d'; gb=2.49
     url='https://huggingface.co/mradermacher/Nemotron-3.5-Content-Safety-GGUF/resolve/4fcb2495f250aa0dba62d7a3b1a18bc6fb5f002a/Nemotron-3.5-Content-Safety.Q4_K_M.gguf' },
  @{ m='both'; dst='guard\llama-b13002-bin-win-cpu-x64.zip'; sha='1828900b9eb96130717f720291b344f5936c8c233ed94523dd680af0d8140f23'; gb=0.03
     url='https://github.com/ggml-org/llama.cpp/releases/download/b13002/llama-b13002-bin-win-cpu-x64.zip' }
)
$KintsugiZipUrl = 'https://github.com/professorpalmer/Kintsugi-27B/releases/download/v1.2.5/Kintsugi-27B-v1.2.5-win-x64.zip'
$KintsugiSumsUrl = 'https://github.com/professorpalmer/Kintsugi-27B/releases/download/v1.2.5/SHA256SUMS.txt'
$WantMirai = $Models -in 'both', 'mirai'; $WantKintsugi = $Models -in 'both', 'kintsugi'
# AMD Radeon (EXPERIMENTAL): no nvidia-smi, and Windows lists an AMD display adapter (PCI vendor 1002) that is not the
# graphics built into a Ryzen processor (many NVIDIA PCs have one: they stay on the NVIDIA path). Kintsugi only:
# Mirai's engine is CUDA-only. Cary Palmer's AMD bundles (amd-v1.0), pinned by SHA-256 and checked against his sums file.
$AmdSumsUrl = 'https://github.com/professorpalmer/Kintsugi-27B/releases/download/amd-v1.0/SHA256SUMS-amd-v1.0.txt'
$AmdZips = @{
  rdna3 = @{ name = 'Kintsugi-27B-amd-v1.0-rdna3-win-x64.zip'; sha = 'cd32555a8060f09a214786d1c6ef7f0e5c7f9ce7720fc196b6c0987dd64abd18'; gb = 0.28 }
  rdna4 = @{ name = 'Kintsugi-27B-amd-v1.0-rdna4-win-x64.zip'; sha = 'eb78f005cc91feb674121a407a26b70f22605d61445a24a35582d705af435f62'; gb = 0.66 }
}
$IsAmd = (-not (Get-Command nvidia-smi -ErrorAction SilentlyContinue)) -and
         @(Get-CimInstance Win32_VideoController -ErrorAction SilentlyContinue | Where-Object { $_.PNPDeviceID -match 'VEN_1002' -and $_.Name -notmatch 'Radeon(\(TM\))?( \d+M)? Graphics\s*$' }).Count -gt 0
if ($IsAmd) {
    if ($Models -eq 'mirai') { Fail 'Mirai needs an NVIDIA card (its engine is CUDA-only). On this AMD card, install Kintsugi: -Models kintsugi.' }
    $Models = 'kintsugi'; $WantMirai = $false; $WantKintsugi = $true
}
$Needed = $Files | Where-Object { $_.m -eq 'both' -or ($_.m -eq 'mirai' -and $WantMirai) -or ($_.m -eq 'kintsugi' -and $WantKintsugi) }

Say "hermes-local-27b installer" Cyan
Say "  install folder : $InstallDir"
Say "  Hermes profile : $HermesProfile  ($ProfileHome)"
Say "  models         : $Models   downloads up to ~$([math]::Round((($Needed | ForEach-Object { $_.gb }) | Measure-Object -Sum).Sum + 0.7,1)) GB"
if ($IsAmd) { Say '  GPU            : AMD Radeon. AMD support is EXPERIMENTAL (not yet tested on a real AMD card): Kintsugi only.' Yellow }
# "$(...)": with no console input Read-Host returns $null, and "$null -notmatch" is False, which would mean "yes".
if (-not $Yes) { if ("$(Read-Host 'Continue? (y/n)')" -notmatch '^[yY]') { Say 'Nothing installed.'; exit 0 } }

# ── 1. checks ───────────────────────────────────────────────────────────────────────────────────────────────────
if (-not [Environment]::Is64BitOperatingSystem) { Fail 'Windows x64 is required.' }
$smi = Get-Command nvidia-smi -ErrorAction SilentlyContinue
if (-not $smi -and -not $IsAmd) { Fail 'No NVIDIA GPU found (nvidia-smi missing). This installer needs an NVIDIA card (or, experimental, an AMD Radeon RX 7000 / RX 9000 card with 16 GB).' }
if ($IsAmd) {
    # Display adapters from AMD: the name, the driver, and the card's own memory (the driver's registry value: Win32's
    # AdapterRAM stops at 4 GB). Without the AMD driver Windows shows "Microsoft Basic Display Adapter". Integrated
    # Radeon graphics are left out, as in Cary's launcher.
    $memByName = @{}
    Get-ChildItem 'HKLM:\SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}' -ErrorAction SilentlyContinue | ForEach-Object {
        $p = Get-ItemProperty $_.PSPath -ErrorAction SilentlyContinue
        $q = if ($p) { $p.'HardwareInformation.qwMemorySize' } else { $null }
        if ($q -and "$($p.MatchingDeviceId)" -match '(?i)ven_1002') {
            $memByName["$($p.DriverDesc)"] = if ($q -is [byte[]]) { [BitConverter]::ToInt64($q, 0) } else { [int64]$q }
        }
    }
    $amdCards = @(Get-CimInstance Win32_VideoController -ErrorAction SilentlyContinue | Where-Object { $_.PNPDeviceID -match 'VEN_1002' } | ForEach-Object {
        [pscustomobject]@{ Name = $_.Name; Driver = $_.DriverVersion; Basic = $_.Name -match '^Microsoft Basic Display'
                           IGpu = $_.Name -match 'Radeon(\(TM\))?( \d+M)? Graphics\s*$'; MiB = [int](($memByName[$_.Name] + 0) / 1MB) } })
    if (-not @($amdCards | Where-Object { -not $_.Basic }).Count) { Fail 'The AMD card has no AMD driver (Windows shows it as Microsoft Basic Display Adapter). Install AMD Software: Adrenalin Edition from https://www.amd.com/en/support, restart, then run this again.' }
    $amd = @($amdCards | Where-Object { -not $_.Basic -and -not $_.IGpu } | Sort-Object MiB -Descending)[0]
    if (-not $amd) { Fail 'No NVIDIA GPU found (nvidia-smi missing), and the only AMD graphics are integrated in the processor. This installer needs an NVIDIA card with 12 GB or more (or, experimental, an AMD Radeon RX 7000 / RX 9000 card with 16 GB).' }
    Say "GPU  $($amd.Name)  $(if ($amd.MiB) { "$($amd.MiB) MiB" } else { 'memory size unknown' })  AMD driver $($amd.Driver)"
    Say 'note  AMD support is EXPERIMENTAL: not yet tested on a real AMD card. Please report how it went (docs\OTHER-GPUS.md, "AMD").' Yellow
    $VramMiB = if ($TestVramMiB) { $TestVramMiB } else { $amd.MiB }
    # On AMD the whole chat memory stays on the card (no tier in system RAM): 12 GB cards have no room for a useful window.
    if ($VramMiB -and $VramMiB -lt 15000) { Fail "Kintsugi on AMD needs a card with 16 GB or more (the whole chat memory stays on the card); this card has $VramMiB MiB." }
    $Fam = if ($AmdFamily) { $AmdFamily }
           elseif ($amd.Name -match 'RX 90[67]0|RX 9060|R9700|AI PRO R9') { 'rdna4' }
           elseif ($amd.Name -match 'RX 7[789]\d\d|PRO W7[789]\d\d') { 'rdna3' }
           else { Fail "$($amd.Name): not a card Cary Palmer's AMD builds support (RDNA3: RX 7900 / 7800, Radeon PRO W7900 / W7800 / W7700; RDNA4: RX 9070 / 9060 XT, Radeon AI PRO R9700). If it is one of them, run again with -AmdFamily rdna3 or rdna4." }
    Say "AMD  family $($Fam): Cary Palmer's Kintsugi-27B amd-v1.0 $Fam bundle" Cyan
    $SmallCard = $false
    $Ctx = 262144          # the real window comes from Cary's launcher (dry run) once the bundle is here
} else {
$gpu = (& nvidia-smi --query-gpu=name,memory.total,driver_version,compute_cap --format=csv,noheader,nounits | Select-Object -First 1).Split(',') | ForEach-Object { $_.Trim() }
Say "GPU  $($gpu[0])  $($gpu[1]) MiB  driver $($gpu[2])  compute $($gpu[3])"
$VramMiB = if ($TestVramMiB) { $TestVramMiB } else { [int]$gpu[1] }
if ($VramMiB -lt 11500) { Fail "These models need an NVIDIA card with at least 12 GB of video memory; this card has $VramMiB MiB." }
$RamGB = [math]::Round((Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory / 1GB)
# Smaller cards (12-24 GB, e.g. RTX 5070 / 5080 / 4070 / 4080): the weights stay on the card, and the part of the
# chat memory (K/V cache) that doesn't fit spills into system RAM. The plugin sizes that split each time a model
# starts, from the card's free memory (Cary Palmer's formulas). The window is picked from the PC's RAM.
$SmallCard = $VramMiB -lt 31000
$Ctx = 262144
if ($SmallCard) {
    $Ctx = if ($RamGB -ge 30) { 262144 } elseif ($RamGB -ge 22) { 131072 } else { 65536 }
    Say "Smaller card mode: $VramMiB MiB video memory, $RamGB GB RAM -> $([math]::Round($Ctx/1000))K-token chat window" Cyan
    if ($RamGB -lt 15) { Say 'note  16 GB of RAM or more is recommended; with less, close other programs while chatting.' Yellow }
}
if ([double]($gpu[2].Split('.')[0]) -lt 580) { Fail "NVIDIA driver 580 or newer is required (Kintsugi's engine); you have $($gpu[2])." }
}   # end of the NVIDIA checks (unchanged)
$hv = (& hermes --version 2>$null | Select-Object -First 1)
if (-not $hv) { Fail 'Hermes was not found on PATH. Install the Hermes desktop app first (it adds the hermes command).' }
Say "Hermes  $hv"
if ($hv -match 'v0\.(\d+)\.' -and [int]$Matches[1] -lt 23) { Fail 'Hermes 0.23 or newer is required (update Hermes first).' }
$free = [math]::Round((Get-PSDrive ($InstallDir.Substring(0,1))).Free / 1GB)
if ($free -lt 30) { Fail "At least 30 GB free is needed on the install drive; $free GB free." }

# ── 2. downloads ────────────────────────────────────────────────────────────────────────────────────────────────
function Get-Sha($p) { (Get-FileHash $p -Algorithm SHA256).Hash.ToLower() }
function Get-Verified($url, $sha, $dst) {
    $full = Join-Path $InstallDir $dst
    New-Item -ItemType Directory -Force (Split-Path $full) | Out-Null
    if ((Test-Path $full) -and (Get-Sha $full) -eq $sha) { Say "ok    $dst (already here)" Green; return }
    if ($ReuseFrom) {
        $cand = Get-ChildItem $ReuseFrom -Recurse -File -Filter (Split-Path $dst -Leaf) -ErrorAction SilentlyContinue | Select-Object -First 1
        if ($cand -and (Get-Sha $cand.FullName) -eq $sha) {
            try { New-Item -ItemType HardLink -Path $full -Target $cand.FullName -Force | Out-Null } catch { Copy-Item $cand.FullName $full -Force }
            Say "ok    $dst (reused from $ReuseFrom)" Green; return
        }
    }
    Say "get   $dst"
    & curl.exe -L --fail --retry 5 --retry-delay 5 -C - -o $full $url
    if ($LASTEXITCODE -ne 0) { Fail "download failed: $url" }
    if ((Get-Sha $full) -ne $sha) { Move-Item $full "$full.bad" -Force; Fail "checksum mismatch for $dst (kept as .bad)" }
    Say "ok    $dst (verified)" Green
}
foreach ($f in $Needed) { Get-Verified $f.url $f.sha $f.dst }
# the guard's judge engine: the CPU-only llama.cpp build, unpacked into guardin (again when the pinned build changes)
$GuardBin = Join-Path $InstallDir 'guardin'
$GuardZip = Join-Path $InstallDir 'guard\llama-b13002-bin-win-cpu-x64.zip'
if (-not (Test-Path (Join-Path $GuardBin 'llama-server.exe')) -or -not (Test-Path (Join-Path $GuardBin 'b13002.txt'))) {
    if (Test-Path $GuardBin) { Move-Item $GuardBin (Join-Path $InstallDir ('guardin-old-' + (Get-Date -Format 'yyyyMMdd-HHmmss'))) }
    Expand-Zip $GuardZip $GuardBin
    Set-Content (Join-Path $GuardBin 'b13002.txt') 'llama.cpp b13002, win-cpu-x64 (child-safety guard judge)' -Encoding ASCII
}
Say 'ok    child-safety guard (Nemotron 3.5 Content Safety on the CPU)' Green

if ($IsAmd) {
    # Cary's AMD bundle for this family: the pinned SHA-256 must also be the one in his SHA256SUMS-amd-v1.0.txt.
    function Install-AmdBundle($fam) {
        $z = $AmdZips[$fam]
        $dir = Join-Path $InstallDir "kintsugi\amd-$fam"
        if (Test-Path (Join-Path $dir 'Kintsugi-27B\bin\llama-server.exe')) { Say "ok    Kintsugi AMD engine ($fam, already here)" Green; return }
        $sums = Join-Path $InstallDir 'kintsugi\SHA256SUMS-amd-v1.0.txt'
        New-Item -ItemType Directory -Force (Split-Path $sums) | Out-Null
        & curl.exe -L --fail -s -S -o $sums $AmdSumsUrl
        if ($LASTEXITCODE -ne 0) { Fail "download failed: $AmdSumsUrl" }
        $listed = ((Get-Content $sums | Select-String ([regex]::Escape($z.name))).Line -split '\s+')[0]
        if ("$listed".ToLower() -ne $z.sha) { Fail "Cary's SHA256SUMS-amd-v1.0.txt lists $listed for $($z.name), this installer expects $($z.sha). Nothing installed from it." }
        $zip = Join-Path $InstallDir "kintsugi\$($z.name)"
        if ($ReuseFrom) { $c = Get-ChildItem $ReuseFrom -Recurse -File -Filter $z.name -ErrorAction SilentlyContinue | Select-Object -First 1; if ($c -and (Get-Sha $c.FullName) -eq $z.sha) { Copy-Item $c.FullName $zip -Force } }
        if (-not ((Test-Path $zip) -and (Get-Sha $zip) -eq $z.sha)) { Say "get   $($z.name) ($($z.gb) GB)"; & curl.exe -L --fail --retry 5 -C - -o $zip "https://github.com/professorpalmer/Kintsugi-27B/releases/download/amd-v1.0/$($z.name)" }
        if ((Get-Sha $zip) -ne $z.sha) { Move-Item $zip "$zip.bad" -Force; Fail "checksum mismatch for $($z.name) (kept as .bad)" }
        Say "ok    $($z.name) (verified against SHA256SUMS-amd-v1.0.txt)" Green
        Expand-Zip $zip $dir
        if (-not (Test-Path (Join-Path $dir 'Kintsugi-27B\bin\llama-server.exe'))) { Fail "the AMD bundle did not unpack to $dir\Kintsugi-27B" }
    }
    # Cary's launcher in dry-run mode: it finds the card (the real gfx id), checks the bundle matches it, and prints the
    # window that fits now. It starts nothing.
    function Invoke-AmdDryRun($fam, $vision) {
        $sv = Join-Path $InstallDir "kintsugi\amd-$fam\Kintsugi-27B\start-server.ps1"
        $set = @{ KINTSUGI_MODEL = (Join-Path $InstallDir 'kintsugi\models\Kintsugi-27B-12G.gguf')
                  KINTSUGI_MMPROJ = (Join-Path $InstallDir 'kintsugi\models\mmproj-Qwen3.8-27B-Q8_0.gguf'); KINTSUGI_LAYER = '0'; KINTSUGI_VISION = $vision }
        foreach ($k in $set.Keys) { Set-Item "env:$k" $set[$k] }
        try { $o = @(& powershell -NoProfile -ExecutionPolicy Bypass -File $sv -DryRun 2>&1 | ForEach-Object { "$_" }); $code = $LASTEXITCODE }
        finally { foreach ($k in $set.Keys) { Remove-Item "env:$k" -ErrorAction SilentlyContinue } }
        $o | ForEach-Object { Add-Content -Path $Log -Value "dry run ($fam, vision $vision): $_" -Encoding UTF8 }
        @{ code = $code; out = ($o -join "`n") }
    }
    Install-AmdBundle $Fam
    $r = Invoke-AmdDryRun $Fam 'auto'
    if ($r.code -ne 0 -and $r.out -match 'needs the (RDNA\d) bundle') {
        $Fam = $Matches[1].ToLower(); Say "note  Cary's launcher says this card needs the $Fam bundle: getting that one" Yellow
        Install-AmdBundle $Fam; $r = Invoke-AmdDryRun $Fam 'auto'
    }
    if ($r.code -ne 0 -and $r.out -match 'only \d+ tokens of K/V fit') {
        $r2 = Invoke-AmdDryRun $Fam 'cpu'
        if ($r2.code -eq 0) { $r = $r2; Say 'note  little free video memory now: the vision encoder will run on the CPU when the card has no room for it' Yellow }
    }
    if ($r.code -ne 0) { Fail ("Cary's AMD launcher (dry run) stopped:`n  " + (($r.out -split "`n" | Where-Object { $_.Trim() } | Select-Object -First 6) -join "`n  ")) }
    if ($r.out -notmatch '(?m)^kv\s+(q8_0|q4_0), window (\d+) tokens') { Fail 'could not read the chat window from the AMD launcher''s dry run (see the log)' }
    $Ctx = [int]$Matches[2]
    Say "ok    $((($r.out -split "`n") | Where-Object { $_ -match '^card ' } | Select-Object -First 1))" Green
    Say "ok    chat window $Ctx tokens ($($Matches[1]) cache), all on the card. Close other programs that use the card before chatting for the most room." Green
}
if ($WantKintsugi -and -not $IsAmd) {
    $kb = Join-Path $InstallDir 'kintsugi\bundle\Kintsugi-27B\bin\llama-server.exe'
    if (-not (Test-Path $kb)) {
        $zip = Join-Path $InstallDir 'kintsugi\Kintsugi-27B-v1.2.5-win-x64.zip'
        $sums = Join-Path $InstallDir 'kintsugi\SHA256SUMS.txt'
        & curl.exe -L --fail -s -S -o $sums $KintsugiSumsUrl
        $want = ((Get-Content $sums | Select-String 'win-x64\.zip').Line -split '\s+')[0].ToLower()
        if ($ReuseFrom) { $c = Get-ChildItem $ReuseFrom -Recurse -File -Filter 'Kintsugi-27B-v1.2.5-win-x64.zip' -ErrorAction SilentlyContinue | Select-Object -First 1; if ($c -and (Get-Sha $c.FullName) -eq $want) { Copy-Item $c.FullName $zip -Force } }
        if (-not ((Test-Path $zip) -and (Get-Sha $zip) -eq $want)) { Say 'get   Kintsugi-27B v1.2.5 Windows bundle'; & curl.exe -L --fail --retry 5 -C - -o $zip $KintsugiZipUrl }
        if ((Get-Sha $zip) -ne $want) { Fail 'Kintsugi bundle checksum does not match its SHA256SUMS.txt' }
        Expand-Zip $zip (Join-Path $InstallDir 'kintsugi\bundle')
    }
    Say 'ok    Kintsugi engine (Cary Palmer, v1.2.5)' Green
}

# ── 3. Mirai engine ─────────────────────────────────────────────────────────────────────────────────────────────
$MiraiExe = Join-Path $InstallDir 'build\bin\llama-server.exe'
# Prebuilt engine for RTX 50 cards (compute 12.0), built from the same pinned commits; see the GitHub release notes.
$Sm120Url = 'https://github.com/HoboStank/hermes-local-27b/releases/download/mirai-engine-sm120-v1/mirai-s-ada-engine-sm120-win-x64.zip'
$Sm120Sha = '4393a40974da7bc3b853eb2393ab34532c99c3c4a08772b835ce7bd7c7717be6'
# Same source, built for RTX 30 (sm_86) and RTX 40 (sm_89).
$Sm8xUrl = 'https://github.com/HoboStank/hermes-local-27b/releases/download/mirai-engine-sm86-sm89-v1/mirai-s-ada-engine-sm86-sm89-win-x64.zip'
$Sm8xSha = '25012778ca3150dbcaca9f44a32dd97b5c3e7d6c31ef35b6685fdd1a0e5e34c3'
$ReuseEngine = $ReuseFrom -and (Test-Path (Join-Path $ReuseFrom 'build\bin\llama-server.exe'))
if ($WantMirai -and -not (Test-Path $MiraiExe) -and -not $MiraiEngineZip -and -not $ReuseEngine) {
    if ($gpu[3] -eq '12.0') {
        $MiraiEngineZip = $Sm120Url; $MiraiEngineSha256 = $Sm120Sha
        Say 'RTX 50 card: using the prebuilt Mirai engine (sm_120) instead of building it' Cyan
    } elseif ($gpu[3] -in '8.6', '8.9') {
        $MiraiEngineZip = $Sm8xUrl; $MiraiEngineSha256 = $Sm8xSha
        Say "RTX $(if ($gpu[3] -eq '8.9') { '40' } else { '30' }) card: using the prebuilt Mirai engine (sm_86/sm_89) instead of building it" Cyan
    }
}
if ($WantMirai -and -not (Test-Path $MiraiExe)) {
    if ($MiraiEngineZip) {
        $z = Join-Path $InstallDir 'mirai-engine.zip'
        if ($MiraiEngineZip -match '^https?://') {
            if (-not $MiraiEngineSha256) { Fail 'A downloaded engine zip needs -MiraiEngineSha256 so it can be checked.' }
            Say "get   Mirai engine ($MiraiEngineZip)"
            & curl.exe -L --fail --retry 5 --retry-delay 5 -o $z $MiraiEngineZip
            if ($LASTEXITCODE -ne 0) { Fail "download failed: $MiraiEngineZip" }
        } else { Copy-Item $MiraiEngineZip $z -Force }
        if ($MiraiEngineSha256 -and (Get-Sha $z) -ne $MiraiEngineSha256.ToLower()) { Move-Item $z "$z.bad" -Force; Fail 'Mirai engine zip checksum mismatch (kept as .bad)' }
        New-Item -ItemType Directory -Force (Split-Path $MiraiExe) | Out-Null
        Expand-Zip $z (Join-Path $InstallDir 'build\bin')
        if (-not (Test-Path $MiraiExe)) { Fail 'The engine zip did not contain llama-server.exe at its top level.' }
        Say 'ok    Mirai engine (prebuilt zip, verified)' Green
    } elseif ($ReuseFrom -and (Test-Path (Join-Path $ReuseFrom 'build\bin\llama-server.exe'))) {
        New-Item -ItemType Directory -Force (Split-Path $MiraiExe) | Out-Null
        Copy-Item (Join-Path $ReuseFrom 'build\bin\*') (Split-Path $MiraiExe) -Force
        Say "ok    Mirai engine (reused from $ReuseFrom)" Green
    } else {
        $vs = & "${env:ProgramFiles(x86)}\Microsoft Visual Studio\Installer\vswhere.exe" -latest -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath 2>$null
        $cuda = Get-ChildItem 'C:\Program Files\NVIDIA GPU Computing Toolkit\CUDA' -Directory -Filter 'v13*' -ErrorAction SilentlyContinue | Sort-Object Name -Descending | Select-Object -First 1
        if ($vs -and $cuda) {
            Say "build Mirai engine from source (about 30 minutes; VS: $vs; CUDA: $($cuda.Name))" Yellow
            $src = Join-Path $InstallDir 'mirai-s-ada'
            if (-not (Test-Path $src)) {
                & git clone --recurse-submodules https://github.com/professorpalmer/mirai-s-ada $src
                & git -C $src checkout b50ce0a48e7491454a59fb2b53d8c2709afc9ba0
                & git -C "$src\engine" fetch --depth 1 origin serve/bundle-20261120; & git -C "$src\engine" checkout 07ba0c53982150ba7ad96a100f8e1d782c09f665
            }
            Copy-Item (Join-Path $Repo 'engine\build-mirai-engine.cmd') $InstallDir -Force
            $env:CUDA_PATH = $cuda.FullName
            & cmd.exe /c (Join-Path $InstallDir 'build-mirai-engine.cmd') 2>&1 | ForEach-Object { Add-Content -Path $Log -Value "$_" -Encoding UTF8 }
            if (-not (Test-Path $MiraiExe)) { Fail "Mirai engine build failed; see $Log" }
            Get-ChildItem "$($cuda.FullName)\bin\x64", "$($cuda.FullName)\bin" -Filter '*64_13.dll' -ErrorAction SilentlyContinue | Where-Object { $_.Name -match '^(cudart|cublas|cublasLt)64_13' } | Copy-Item -Destination (Split-Path $MiraiExe) -Force
        } else {
            Say 'skip  Mirai engine: no prebuilt zip given and no Visual Studio 2022 C++ + CUDA 13 found. Kintsugi is installed; see docs\MIRAI-ENGINE.md to add Mirai later.' Yellow
            $WantMirai = $false
        }
    }
}
if ($WantMirai) { Get-Verified $Files[2].url $Files[2].sha $Files[2].dst }   # vector (both models use it)

# ── 4. launch settings + key ────────────────────────────────────────────────────────────────────────────────────
$ports = @{ 'mirai-launch.json' = $PortBase; 'kintsugi-launch.json' = $PortBase + 1 }
foreach ($n in $ports.Keys) {
    # AMD: Kintsugi from config\kintsugi-amd-launch.json (Cary's AMD launcher's settings) with this family's bundle
    $src = if ($IsAmd -and $n -eq 'kintsugi-launch.json') { 'kintsugi-amd-launch.json' } else { $n }
    $raw = Get-Content (Join-Path $Repo "config\$src") -Raw
    if ($IsAmd) { $raw = $raw.Replace('{root}/kintsugi/amd/', "{root}/kintsugi/amd-$Fam/") }
    $j = $raw | ConvertFrom-Json
    $j.port = $ports[$n]
    # llama-server listens on port + 2; Hermes talks to the child-safety guard on port (plugin guard.py)
    $j | Add-Member -NotePropertyName engine_port -NotePropertyValue ($ports[$n] + 2) -Force
    if ($IsAmd -and $n -eq 'kintsugi-launch.json') {
        # sized by the plugin at every start (Cary's AMD rules); ctx = the window found now, which Hermes is told
        $j | Add-Member -NotePropertyName vram_plan -NotePropertyValue ([ordered]@{ engine = 'kintsugi-amd'; ctx = $Ctx; vision = 'auto' }) -Force
    } elseif ($IsAmd) {
        $j | Add-Member -NotePropertyName unsupported -NotePropertyValue 'Mirai needs an NVIDIA card (its engine is CUDA-only). On this AMD card, use Kintsugi (local).' -Force
    }
    if ($SmallCard) {
        $eng = $n.Split('-')[0]
        # mirai: q8_0 cache, vision encoder on the CPU (Cary's 12 GB defaults); kintsugi: q4_0, vision on the GPU from 16 GB
        $plan = [ordered]@{ engine = $eng; ctx = $Ctx; kv = $(if ($eng -eq 'mirai') { 'q8_0' } else { 'q4_0' }); vision = $(if ($eng -eq 'mirai') { 'cpu' } else { 'auto' }) }
        $j | Add-Member -NotePropertyName vram_plan -NotePropertyValue $plan -Force
    }
    # No BOM: Windows PowerShell 5.1's "-Encoding UTF8" adds one and Python's json.load rejects it.
    [IO.File]::WriteAllText((Join-Path $InstallDir $n), ($j | ConvertTo-Json -Depth 6), (New-Object Text.UTF8Encoding $false))
}
$KeyFile = Join-Path $InstallDir 'state\api-key.txt'
New-Item -ItemType Directory -Force (Split-Path $KeyFile) | Out-Null
if (-not (Test-Path $KeyFile)) { $b = New-Object byte[] 24; [Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($b); [IO.File]::WriteAllText($KeyFile, (($b | ForEach-Object { $_.ToString('x2') }) -join '')) }
$Key = (Get-Content $KeyFile -Raw).Trim()

# ── 5. Hermes profile + plugin ──────────────────────────────────────────────────────────────────────────────────
if (-not (Test-Path (Join-Path $ProfileHome 'profile.yaml')) -and -not (Test-Path (Join-Path $ProfileHome 'config.yaml'))) { Say "create Hermes profile $HermesProfile"; Invoke-HermesLogged profile create $HermesProfile --no-credentials --description 'Local 27B models (Mirai, Kintsugi), plain and uncensored' }
if (-not (Test-Path $ProfileHome)) { Fail "could not create Hermes profile $HermesProfile" }
$Backup = Join-Path $ProfileHome ("backups\before-local-27b-" + (Get-Date -Format 'yyyyMMdd-HHmmss'))
New-Item -ItemType Directory -Force $Backup | Out-Null
if (Test-Path (Join-Path $ProfileHome 'config.yaml')) { Copy-Item (Join-Path $ProfileHome 'config.yaml') $Backup }; if (Test-Path (Join-Path $ProfileHome '.env')) { Copy-Item (Join-Path $ProfileHome '.env') $Backup }
# 12 GB cards: Kintsugi first (its q4_0 cache keeps ~3x more of the chat on the card than Mirai's, so long chats stay fast)
# The default is the plain entry (no refusal vector); the "(local, uncensored)" entries are one pick away in the picker.
$primary = if ($WantMirai -and -not ($WantKintsugi -and $VramMiB -lt 14000)) { @('mirai-plain', 'mirai-vision') } else { @('kintsugi-plain', 'kintsugi-vision') }
foreach ($kv in @(@('model.provider', $primary[0]), @('model.default', $primary[1]), @('model.context_length', "$Ctx"),
                  @('auxiliary.compression.timeout', '900'), @('auxiliary.vision.timeout', '300'), @('auxiliary.approval.timeout', '180'))) {
    Invoke-HermesLogged -p $HermesProfile config set $kv[0] $kv[1]
}
$envFile = Join-Path $ProfileHome '.env'
$envLines = if (Test-Path $envFile) { @(Get-Content $envFile | Where-Object { $_ -notmatch '^MIRAI_LOCAL_API_KEY=' }) } else { @() }
[IO.File]::WriteAllLines($envFile, $envLines + "MIRAI_LOCAL_API_KEY=$Key")

$PluginDir = Join-Path $ProfileHome 'plugins\model-providers\local-27b'
$Upgrade = Test-Path $PluginDir
if ($Upgrade) { Move-Item $PluginDir (Join-Path $Backup 'plugin-local-27b') }
New-Item -ItemType Directory -Force (Split-Path $PluginDir) | Out-Null
Copy-Item -Recurse (Join-Path $Repo 'plugin\local-27b') $PluginDir
[IO.File]::WriteAllText((Join-Path $PluginDir 'root.txt'), $InstallDir)
Say "ok    plugin installed ($PluginDir)" Green

# Reachability: the main gateway must serve this profile, or the profile needs its own (standalone) gateway.
# Hermes loads plugin code once per process: an UPGRADE restarts the gateway that holds the old code (bots reconnect
# in seconds). A new profile needs no restart: the main gateway picks it up on its next rescan (<= 30 s).
if ($Upgrade) {
    $gs = (& hermes -p $HermesProfile gateway status 2>&1 | Out-String)
    if ($gs -match 'multiplexer') { Invoke-HermesLogged gateway restart } else { Invoke-HermesLogged -p $HermesProfile gateway stop }
}
$served = $false
foreach ($i in 1..12) {
    Start-Sleep 5
    $st = (& hermes -p $HermesProfile gateway status 2>&1 | Out-String)
    if ($st -match 'running via the default-profile multiplexer') { $served = $true; break }
}
if (-not $served) {
    Say 'note  the main Hermes gateway does not serve this profile (another profile runs its own gateway); using the standalone shim' Yellow
    Invoke-HermesLogged -p $HermesProfile config set gateway.standalone true --force
} else { Say 'ok    profile served by the main Hermes gateway' Green }

# ── 6. theme (optional) ─────────────────────────────────────────────────────────────────────────────────────────
if (-not $NoTheme) {
    $tp = Join-Path $HermesHome 'desktop-plugins\glacier-theme\plugin.js'
    $js = Get-Content (Join-Path $Repo 'theme\glacier-theme\plugin.js') -Raw
    $existing = @()
    if (Test-Path $tp) { if ((Get-Content $tp -Raw) -match "AUTO_APPLY_PROFILES = \[([^\]]*)\]") { $existing = [regex]::Matches($Matches[1], "'([^']+)'") | ForEach-Object { $_.Groups[1].Value } } }
    $list = @($existing + $HermesProfile | Select-Object -Unique | ForEach-Object { "'$_'" }) -join ', '
    $js = [regex]::Replace($js, "AUTO_APPLY_PROFILES = \[[^\]]*\]", "AUTO_APPLY_PROFILES = [$list]")
    New-Item -ItemType Directory -Force (Split-Path $tp) | Out-Null
    [IO.File]::WriteAllText($tp, $js)
    New-Item -ItemType Directory -Force (Join-Path $ProfileHome 'skins') | Out-Null
    Copy-Item (Join-Path $Repo 'theme\glacier.yaml') (Join-Path $ProfileHome 'skins\glacier.yaml') -Force
    Say "ok    Glacier theme (applied once to $HermesProfile)" Green
}

# ── 7. smoke test ───────────────────────────────────────────────────────────────────────────────────────────────
$pass = $true
if (-not $NoSmokeTest) {
    $tests = @()
    # Each switch between entries restarts the model (15-60 s): the uncensored test also proves the vector loads.
    if ($WantKintsugi) { $tests += ,@('Kintsugi (local)', 'kintsugi-plain', 'kintsugi-vision'); $tests += ,@('Kintsugi (local, uncensored)', 'kintsugi-local', 'kintsugi-uncensored-vision') }
    if ($WantMirai) { $tests += ,@('Mirai (local)', 'mirai-plain', 'mirai-vision'); $tests += ,@('Mirai (local, uncensored)', 'mirai-local', 'mirai-uncensored-vision') }
    foreach ($t in $tests) {
        $t0 = Get-Date
        $out = (& hermes -p $HermesProfile --provider $t[1] -m $t[2] -z 'Answer with only the number: what is 17 times 23?' 2>&1 | Out-String)
        $ok = $out -match '391'
        Say ("{0,-5} {1,-28} {2} ({3}s)" -f $(if ($ok) { 'PASS' } else { 'FAIL' }), $t[0], (($out.Trim() -split "`n")[-1]).Trim(), [int]((Get-Date) - $t0).TotalSeconds) $(if ($ok) { 'Green' } else { 'Red' })
        if (-not $ok) { $pass = $false }
    }
    # the guard answers on the public port and its judge is loaded
    try { $gh = Invoke-RestMethod -Uri "http://127.0.0.1:$PortBase/guard/health" -TimeoutSec 10 } catch { $gh = $null }
    $gok = $gh -and $gh.guard -eq 'on' -and $gh.judge -eq 'ready'
    Say ("{0,-5} {1,-28} {2}" -f $(if ($gok) { 'PASS' } else { 'FAIL' }), 'child-safety guard', $(if ($gh) { "on, judge $($gh.judge)" } else { 'not answering' })) $(if ($gok) { 'Green' } else { 'Red' })
    if (-not $gok) { $pass = $false }
}
Say ''
if ($pass) { Say 'Done. Open Hermes, pick the profile, start a New session and choose a model:' Cyan; Say '  Mirai (local) or Kintsugi (local): the models as published' Cyan; Say '  ... (local, uncensored): the same model with alesha-pro''s refusal vector (see SAFETY.md)' Cyan }
Say $(if ($pass) { '' } else { "Installed, but a test chat failed: see $Log and $InstallDir\logs\" }) $(if ($pass) { 'Cyan' } else { 'Red' })
if ($IsAmd) {
    Say 'AMD support is EXPERIMENTAL and this is one of its first runs on a real card. Please send a report, it takes a minute:' Yellow
    Say "  powershell -ExecutionPolicy Bypass -File `"$(Join-Path $Repo 'tests\amd_report.ps1')`" -InstallDir `"$InstallDir`" -HermesProfile $HermesProfile" Yellow
}
Say "Log: $Log"
