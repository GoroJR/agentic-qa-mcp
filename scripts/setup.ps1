#Requires -Version 5.1
<#
.SYNOPSIS
    Set up this project on a fresh Windows machine: virtualenv, dependencies, .env, verification.

.DESCRIPTION
    Idempotent - safe to re-run. It never overwrites an existing .env, and it
    never prints or asks for your API key.

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File scripts\setup.ps1
#>
[CmdletBinding()]
param(
    [switch]$SkipTests,
    [switch]$Force   # recreate the virtualenv from scratch
)

$ErrorActionPreference = 'Stop'
$MinMajor = 3
$MinMinor = 10

function Step($m) { Write-Host "`n==> $m" -ForegroundColor Cyan }
function Ok($m)   { Write-Host "    ok    $m" -ForegroundColor Green }
function Note($m) { Write-Host "    note  $m" -ForegroundColor Yellow }
function Die($m)  { Write-Host "`nSETUP FAILED: $m" -ForegroundColor Red; exit 1 }

# Repo root is the parent of scripts\, so the script works from any directory.
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root
Write-Host "Project: $Root" -ForegroundColor White

# ---------------------------------------------------------------- Python
Step "Looking for Python $MinMajor.$MinMinor or newer"

function Find-Python {
    # 'py' first: on Windows the launcher is the reliable one. A bare 'python'
    # is often the Microsoft Store alias, which is not an interpreter - it
    # prints an advert and exits non-zero, which the version check below
    # filters out.
    $candidates = @(
        @{ Exe = 'py';      Pre = @('-3') },
        @{ Exe = 'python';  Pre = @() },
        @{ Exe = 'python3'; Pre = @() }
    )
    foreach ($c in $candidates) {
        if (-not (Get-Command $c.Exe -ErrorAction SilentlyContinue)) { continue }
        try { $out = (& $c.Exe @($c.Pre + '--version') 2>&1 | Out-String).Trim() }
        catch { continue }
        if ($LASTEXITCODE -ne 0 -or $out -notmatch 'Python (\d+)\.(\d+)') { continue }
        $maj = [int]$Matches[1]
        $min = [int]$Matches[2]
        if ($maj -lt $MinMajor -or ($maj -eq $MinMajor -and $min -lt $MinMinor)) {
            Note "$($c.Exe) is Python $maj.$min - too old, skipping"
            continue
        }
        return [pscustomobject]@{ Exe = $c.Exe; Pre = $c.Pre; Version = "$maj.$min" }
    }
    return $null
}

$py = Find-Python
if (-not $py) {
    Die @"
No usable Python found.

If 'python' printed a Microsoft Store advert, that is an app alias, not an
interpreter. Either:
  1. Install Python from https://www.python.org/downloads/windows/
     and tick "Add python.exe to PATH" in the installer, or
  2. Turn the alias off:
     Settings > Apps > Advanced app settings > App execution aliases
     and switch off both 'python.exe' and 'python3.exe'.

Then open a NEW terminal and run this script again.
"@
}
Ok "Python $($py.Version) via '$($py.Exe) $($py.Pre -join ' ')'"

# ---------------------------------------------------------------- virtualenv
Step "Virtual environment (.venv)"

if ($Force -and (Test-Path .venv)) {
    Remove-Item -Recurse -Force .venv
    Note "removed the existing .venv (-Force)"
}

# PowerShell 7 also runs on macOS and Linux, where a virtualenv puts the
# interpreter in bin/ rather than Scripts\. Resolve both so the script is
# testable off Windows and usable by a teammate on a Mac.
function Get-VenvPython {
    foreach ($rel in @('.venv\Scripts\python.exe', '.venv/bin/python')) {
        $candidate = Join-Path $Root $rel
        if (Test-Path $candidate) { return $candidate }
    }
    return (Join-Path $Root '.venv\Scripts\python.exe')  # Windows path for the error message
}

$venvPython = Get-VenvPython
if (-not (Test-Path $venvPython)) {
    & $py.Exe @($py.Pre + @('-m', 'venv', '.venv'))
    if ($LASTEXITCODE -ne 0) { Die "could not create the virtual environment" }
    Ok "created .venv"
} else {
    Ok ".venv already exists"
}
$venvPython = Get-VenvPython
if (-not (Test-Path $venvPython)) { Die "expected $venvPython but it is not there" }

# ---------------------------------------------------------------- dependencies
Step "Installing dependencies"
& $venvPython -m pip install --quiet --upgrade pip
if ($LASTEXITCODE -ne 0) { Note "pip could not upgrade itself - continuing" }
& $venvPython -m pip install --quiet -r requirements.txt -r requirements-dev.txt
if ($LASTEXITCODE -ne 0) { Die "pip install failed" }
Ok "dependencies installed"

# ---------------------------------------------------------------- .env
Step "Configuration (.env)"

if (-not (Test-Path .env)) {
    if (Test-Path .env.example) {
        Copy-Item .env.example .env
        Ok "created .env from .env.example"
    } else {
        Set-Content -Path .env -Value 'ANTHROPIC_API_KEY=' -Encoding ASCII
        Ok "created an empty .env"
    }
} else {
    Ok ".env already exists - left untouched"
}

# Read only whether a real-looking key is present. The value is never printed,
# logged, or sent anywhere - only its length and whether it is the placeholder.
$keyVal = ''
foreach ($line in (Get-Content .env -ErrorAction SilentlyContinue)) {
    if ($line -match '^\s*ANTHROPIC_API_KEY\s*=\s*(.*)$') {
        $keyVal = $Matches[1].Trim().Trim('"').Trim("'")
    }
}
if ([string]::IsNullOrWhiteSpace($keyVal)) {
    Note "ANTHROPIC_API_KEY is empty - offline tests still run, generation does not"
    Note "Get a key at https://platform.claude.com/settings/keys, then put it in .env"
} elseif ($keyVal -match '\.\.\.' -or $keyVal.Length -lt 20) {
    Note "ANTHROPIC_API_KEY is still the placeholder from .env.example"
    Note "Get a key at https://platform.claude.com/settings/keys, then put it in .env"
} else {
    Ok "ANTHROPIC_API_KEY looks set"
}

# ---------------------------------------------------------------- verify
if (-not $SkipTests) {
    Step "Running the offline test suite (no API calls, no cost)"
    & $venvPython -m pytest -q
    if ($LASTEXITCODE -ne 0) { Die "tests failed - the setup is not usable yet" }
    Ok "all tests passed"
}

# ---------------------------------------------------------------- done
Write-Host "`nSetup complete." -ForegroundColor Green
$activate = if ($venvPython -like '*Scripts*') {
    ".venv\Scripts\Activate.ps1      (PowerShell)`n    .venv\Scripts\activate.bat      (cmd.exe)"
} else {
    'source .venv/bin/activate'
}
# Or skip activation entirely and call the virtualenv's interpreter directly,
# which works from any shell: see the commands below.
$runner = if ($venvPython -like '*Scripts*') { '.venv\Scripts\python.exe' } else { '.venv/bin/python' }
Write-Host @"

Activate the environment in this terminal:
    $activate

Then, with a key in .env, run the generator against a real Apache Jira story:
    $runner -m evals.run_evals --cases real_fineract_client_status_filter --framework v1 --no-judge
    $runner -m evals.run_evals --cases real_fineract_client_status_filter --framework v2 --no-judge

Validate one suite you already have, free and offline:
    $runner -m evals.validate path\to\suite.json --ac path\to\ac.txt
"@ -ForegroundColor White
