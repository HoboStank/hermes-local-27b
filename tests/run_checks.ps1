<#
The repo's checks, run locally (same steps as .github/workflows/checks.yml):
  pwsh tests/run_checks.ps1            run them
  pwsh tests/run_checks.ps1 -Report    run them and post the result to GitHub as the "local-checks" status of HEAD
                                       (needs gh logged in; HEAD must be pushed)
#>
param([switch]$Report)
$ErrorActionPreference = 'Stop'
$repo = Split-Path $PSScriptRoot -Parent
Push-Location $repo
$fails = @()
try {
    foreach ($f in 'install/install.ps1', 'setup.ps1', 'tests/amd_report.ps1', 'tests/amd_dryrun.ps1') {
        $e = $null; [void][System.Management.Automation.Language.Parser]::ParseFile((Resolve-Path $f), [ref]$null, [ref]$e)
        if ($e.Count) { $fails += "$f (PowerShell 7)" }
        $n = powershell -NoProfile -Command "`$e=`$null; [void][System.Management.Automation.Language.Parser]::ParseFile('$(Resolve-Path $f)',[ref]`$null,[ref]`$e); `$e.Count"
        if ([int]$n) { $fails += "$f (Windows PowerShell 5.1)" }
        "parse  $f : 7 -> $($e.Count) errors, 5.1 -> $n errors"
    }
    python -m py_compile plugin/local-27b/__init__.py tests/run_refusal_test.py tests/speed_test.py tests/small_card_test.py tests/test_plan_vram.py tests/test_variants.py tests/test_plan_vram_amd.py
    if ($LASTEXITCODE) { $fails += 'python compile' } else { 'python compiles' }
    python -c "import json,glob; [json.load(open(f, encoding='utf-8')) for f in glob.glob('config/*.json')]; print('config JSON valid')"
    if ($LASTEXITCODE) { $fails += 'config JSON' }
    python tests/test_plan_vram.py
    if ($LASTEXITCODE) { $fails += 'VRAM plan test' }
    python tests/test_variants.py
    if ($LASTEXITCODE) { $fails += 'plain/uncensored test' }
    python tests/test_plan_vram_amd.py
    if ($LASTEXITCODE) { $fails += 'AMD plan test' }
} finally { Pop-Location }

$ok = -not $fails
Write-Host $(if ($ok) { 'ALL CHECKS PASSED' } else { "FAILED: $($fails -join ', ')" }) -ForegroundColor $(if ($ok) { 'Green' } else { 'Red' })
if ($Report) {
    $sha = git -C $repo rev-parse HEAD
    $desc = if ($ok) { 'scripts parse (5.1 + 7), Python, JSON, VRAM plan (NVIDIA + AMD) + plain/uncensored tests: run locally' } else { "failed: $($fails -join ', ')" }
    gh api -X POST "repos/HoboStank/hermes-local-27b/statuses/$sha" -f state=$(if ($ok) { 'success' } else { 'failure' }) -f context=local-checks -f "description=$desc" --silent
    "posted local-checks = $(if ($ok) { 'success' } else { 'failure' }) on $($sha.Substring(0,7))"
}
exit $(if ($ok) { 0 } else { 1 })
