---
name: AMD test report
about: How hermes-local-27b ran on your AMD Radeon card (AMD support is experimental, so every report helps)
title: "AMD test: <your card> on Windows <10 or 11>"
labels: amd-test
---

Thank you for testing! AMD support is experimental: nobody had run it on a real AMD card when it shipped, so your
report is the test.

**Card** (for example RX 7900 XTX, RX 9070 XT):

**Did the installer finish?** (yes / no; if no, paste the last lines it printed, or attach the `logs\install-*.log` file):

**Report** (run this in PowerShell after installing; it copies the report to the clipboard, and it has no user name,
computer name or folder path in it):

```powershell
powershell -ExecutionPolicy Bypass -File "$env:USERPROFILE\hermes-local-27b\installer\tests\amd_report.ps1"
```

```
paste the whole block from "==== hermes-local-27b AMD test report" to "==== end of report ====" here
```

**In Hermes** (optional): did a normal chat work? Did an image work? Anything slow or odd?

**Anything else** (errors, what you saw, what you tried):

If the model itself misbehaves on your card, Cary Palmer's own self-test (`selftest.cmd` in
`hermes-local-27b\kintsugi\amd-rdna3\Kintsugi-27B` or `amd-rdna4`) checks the engine against his CUDA build; its
report belongs in [Kintsugi-27B's AMD issue template](https://github.com/professorpalmer/Kintsugi-27B/issues/new?template=amd-test.md).
