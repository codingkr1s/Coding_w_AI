# Regression test for the Docker handling of start.ps1 (no Docker needed, no server is started).
#
#   powershell -NoProfile -ExecutionPolicy Bypass -File scripts\test-start-docker.ps1
#
# It extracts the real functions Invoke-NativeQuiet and Get-DockerState from start.ps1 (PowerShell parser, not a copy)
# and runs them in a fresh PowerShell process with $ErrorActionPreference = "Stop", as start.ps1 does, against a stub
# `docker` command that behaves like: running Docker, Docker Desktop installed but stopped, and no Docker at all.
# Run it with Windows PowerShell 5.1 (powershell.exe), where the original defect occurred, and optionally with pwsh.
param([string]$Shell = "powershell.exe")
$ErrorActionPreference = "Stop"
$start = Join-Path $PSScriptRoot "..\start.ps1" | Resolve-Path
$work = Join-Path ([IO.Path]::GetTempPath()) ("wingman-start-test-" + [guid]::NewGuid().ToString("N"))
New-Item -ItemType Directory $work | Out-Null

# Stub docker: STUB_MODE=running -> everything succeeds (image inspect follows STUB_IMAGE=present|absent);
# STUB_MODE=stopped -> the daemon is unreachable (message on stderr, exit 1), like a stopped Docker Desktop.
@'
@echo off
if not "%STUB_MODE%"=="running" goto stopped
if not "%1"=="image" exit /b 0
if not "%STUB_IMAGE%"=="absent" exit /b 0
echo Error: No such image: wingman-sandbox:1 1>&2
exit /b 1
:stopped
echo error during connect: the Docker daemon is not reachable (dockerDesktopLinuxEngine pipe not found) 1>&2
exit /b 1
'@ | Set-Content -Encoding ASCII (Join-Path $work "docker.cmd")

$probe = @'
$ErrorActionPreference = "Stop"
$ast = [System.Management.Automation.Language.Parser]::ParseFile($env:START_PS1, [ref]$null, [ref]$null)
foreach ($f in $ast.FindAll({ param($n) $n -is [System.Management.Automation.Language.FunctionDefinitionAst] }, $true)) { Invoke-Expression $f.Extent.Text }
$state = Get-DockerState
$image = if ($state -eq "running") { Invoke-NativeQuiet docker @("image", "inspect", "wingman-sandbox:1") } else { "n/a" }
"$state|$image"
'@
$probeFile = Join-Path $work "probe.ps1"; Set-Content -Encoding UTF8 $probeFile $probe

$cases = @(
  @{ Id = "A1  Docker installed and running, sandbox image present"; Mode = "running"; Image = "present"; Docker = $true; Expect = "running|0" },
  @{ Id = "A1b Docker running, sandbox image absent (first start)";    Mode = "running"; Image = "absent";  Docker = $true; Expect = "running|1" },
  @{ Id = "A2  Docker installed, daemon stopped";                      Mode = "stopped"; Image = "present"; Docker = $true; Expect = "stopped|n/a" },
  @{ Id = "A3  Docker not installed";                                  Mode = "stopped"; Image = "present"; Docker = $false; Expect = "missing|n/a" }
)
$failed = 0
foreach ($c in $cases) {
  $path = if ($c.Docker) { "$work;$env:SystemRoot\System32;$env:SystemRoot\System32\WindowsPowerShell\v1.0" } else { "$env:SystemRoot\System32;$env:SystemRoot\System32\WindowsPowerShell\v1.0" }
  $env:STUB_MODE = $c.Mode; $env:STUB_IMAGE = $c.Image; $env:START_PS1 = "$start"
  $saved = $env:PATH; $env:PATH = $path
  try { $out = (& $Shell -NoProfile -ExecutionPolicy Bypass -File $probeFile 2>&1 | Out-String).Trim() } finally { $env:PATH = $saved }
  $ok = ($out -eq $c.Expect)
  if (-not $ok) { $failed++ }
  "{0}  {1}`n      expected '{2}', got '{3}'" -f $(if ($ok) { "PASS" } else { "FAIL" }), $c.Id, $c.Expect, ($out -replace "\r?\n", " / ")
}
Remove-Item -Recurse -Force $work
if ($failed) { "`n$failed case(s) failed"; exit 1 } else { "`nAll Docker-state cases passed ($Shell)" }
