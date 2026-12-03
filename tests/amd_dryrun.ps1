<#
Runs Cary Palmer's AMD launcher (Kintsugi-27B amd-v1.0 start-server.ps1) in -DryRun mode on the fake PCs of
tests/amd_scenarios.json and writes what it decided to tests/results/amd-dryrun-v1.0.json. tests/test_plan_vram_amd.py
then checks that the plugin's port decides the same (window, K/V type, card, HIP_VISIBLE_DEVICES, speed switches and
every server argument).

No AMD card needed: the launcher's own test hooks (KINTSUGI_TEST_DEVICES, _ADAPTERS, _USED_MIB, _DISPLAY) replace the
device list, the display adapters, Windows' GPU counter and the display check, so it runs no program from bin\ and
starts nothing. Model files are stand-ins of the right size.

  pwsh tests/amd_dryrun.ps1 -Rdna3 <unzipped rdna3 zip>\Kintsugi-27B -Rdna4 <unzipped rdna4 zip>\Kintsugi-27B

Run it again after a new AMD release, then python tests/test_plan_vram_amd.py.
#>
param([Parameter(Mandatory)][string]$Rdna3, [Parameter(Mandatory)][string]$Rdna4,
      [string]$Out = (Join-Path $PSScriptRoot 'results\amd-dryrun-v1.0.json'))
$ErrorActionPreference = 'Stop'
$scen = (Get-Content (Join-Path $PSScriptRoot 'amd_scenarios.json') -Raw | ConvertFrom-Json).scenarios
$work = Join-Path ([IO.Path]::GetTempPath()) ("amd-dryrun-" + [guid]::NewGuid().ToString('N').Substring(0, 8))
New-Item -ItemType Directory -Force $work | Out-Null
# stand-ins: the launcher only checks that the model exists, and reads the projector's size
$model = Join-Path $work 'Kintsugi-27B-12G.gguf'; [IO.File]::WriteAllBytes($model, [byte[]]@())
$mmproj = Join-Path $work 'mmproj-Qwen3.8-27B-Q8_0.gguf'
$fs = [IO.File]::Create($mmproj); $fs.SetLength(629247008); $fs.Close()
$bundles = @{ rdna3 = (Resolve-Path $Rdna3).Path; rdna4 = (Resolve-Path $Rdna4).Path }
$result = [ordered]@{ release = 'amd-v1.0'; made = (Get-Date -Format 'yyyy-MM-dd'); bundles = [ordered]@{}; runs = [ordered]@{} }
foreach ($b in 'rdna3', 'rdna4') {
    $build = [ordered]@{}
    foreach ($l in Get-Content (Join-Path $bundles[$b] 'BUILD.txt')) { if ($l -match '^(\S+) (.*)$') { $build[$Matches[1]] = $Matches[2] } }
    $build['start_server_sha256'] = (Get-FileHash (Join-Path $bundles[$b] 'start-server.ps1') -Algorithm SHA256).Hash.ToLower()
    $result.bundles[$b] = $build
}
$keep = @('KINTSUGI_', 'ESCHA_', 'GGML_', 'LLAMA_', 'HIP_VISIBLE_DEVICES', 'CUDA_VISIBLE_DEVICES', 'ROCR_VISIBLE_DEVICES', 'GPU_DEVICE_ORDINAL')
try {
    foreach ($s in $scen) {
        $dir = $bundles[$s.bundle]
        $devFile = Join-Path $work "$($s.name)-devices.txt"; $s.devices | Set-Content $devFile -Encoding UTF8
        $adFile = Join-Path $work "$($s.name)-adapters.txt"
        @($s.devices | Where-Object { $_ -match '^\s*Device \d+: (.*?), gfx' } | ForEach-Object { "$($Matches[1])|PCI\VEN_1002&DEV_0000&SUBSYS_00000000&REV_00\0" }) | Set-Content $adFile -Encoding UTF8
        $tune = Join-Path $dir 'autotune.txt'
        if (Test-Path $tune) { throw "$tune exists; this script writes its own (move it away first)" }
        if ($s.autotune) { $s.autotune | Set-Content $tune -Encoding UTF8 }
        $envs = @{ KINTSUGI_TEST_DEVICES = $devFile; KINTSUGI_TEST_ADAPTERS = $adFile; KINTSUGI_TEST_USED_MIB = "$($s.used_mib)"
                   KINTSUGI_TEST_DISPLAY = "$($s.display)"; KINTSUGI_TEST_VM = '0'; KINTSUGI_MODEL = $model; KINTSUGI_MMPROJ = $mmproj
                   KINTSUGI_VISION = $s.vision; KINTSUGI_LAYER = '0' }
        # a clean environment for the launcher: none of this PC's own engine or GPU variables
        $saved = @{}
        @(Get-ChildItem env:) | Where-Object { $n = $_.Name; @($keep | Where-Object { $n.StartsWith($_) }).Count } | ForEach-Object { $saved[$_.Name] = $_.Value; Remove-Item "env:$($_.Name)" }
        foreach ($k in $envs.Keys) { Set-Item "env:$k" $envs[$k] }
        try {
            $printed = @(& powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $dir 'start-server.ps1') -DryRun -Port 18194 2>&1 | ForEach-Object { "$_" })
            $code = $LASTEXITCODE
        } finally {
            foreach ($k in $envs.Keys) { Remove-Item "env:$k" -ErrorAction SilentlyContinue }
            foreach ($k in $saved.Keys) { Set-Item "env:$k" $saved[$k] }
            if ($s.autotune) { Remove-Item $tune -Force }
        }
        # no local paths in the recording (it goes into the repo): placeholders for the folders, the user's profile last
        $printed = @($printed | ForEach-Object {
            $_.Replace($dir, "<$($s.bundle) bundle>").Replace($work, '<stand-ins>').Replace($env:USERPROFILE, '%USERPROFILE%') })
        $result.runs[$s.name] = [ordered]@{ exit = $code; out = $printed }
        $kvLine = @($printed | Where-Object { $_ -match '^kv ' }) + @($printed | Where-Object { $_.Trim() } | Select-Object -First 1)
        "{0,-32} exit {1}  {2}" -f $s.name, $code, $kvLine[0]
    }
} finally { Remove-Item $work -Recurse -Force -ErrorAction SilentlyContinue }
New-Item -ItemType Directory -Force (Split-Path $Out) | Out-Null
[IO.File]::WriteAllText($Out, ($result | ConvertTo-Json -Depth 6), (New-Object Text.UTF8Encoding $false))
"wrote $Out"
