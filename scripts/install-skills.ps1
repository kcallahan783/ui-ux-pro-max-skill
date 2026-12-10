<#
.SYNOPSIS
Install chosen skills from this checkout (your fork) into Claude Code.

.DESCRIPTION
Copies .claude/skills/<name> folders from this repository into a skills folder:
your user folder (~/.claude/skills, available in every project) by default, or a
project's .claude/skills with -Target. Tests and caches are left out.

A folder this script installed carries a marker file and is replaced on the next
run (that is how you update). A same-named folder without the marker is someone
else's and is left alone unless you pass -Force.

.EXAMPLE
pwsh scripts/install-skills.ps1
Installs the default set: ui-ux-pro-max, design, brand, design-system.

.EXAMPLE
pwsh scripts/install-skills.ps1 -Skills ui-ux-pro-max -Target C:\SomeProject\.claude\skills

.EXAMPLE
pwsh scripts/install-skills.ps1 -List
#>
[CmdletBinding()]
param(
    [string[]] $Skills = @('ui-ux-pro-max', 'design', 'brand', 'design-system'),
    [string] $Target = (Join-Path $HOME '.claude\skills'),
    [switch] $Force,
    [switch] $List
)

$ErrorActionPreference = 'Stop'
$repoRoot = Split-Path -Parent $PSScriptRoot
$source = Join-Path $repoRoot '.claude\skills'
$marker = '.installed-from-ui-ux-pro-max-fork'
$available = Get-ChildItem -LiteralPath $source -Directory | Select-Object -ExpandProperty Name

if ($List) {
    'Skills in this checkout:'
    $available | ForEach-Object { "  $_" }
    return
}

$unknown = $Skills | Where-Object { $_ -notin $available }
if ($unknown) {
    throw "Not a skill in this checkout: $($unknown -join ', '). Run with -List to see them."
}

New-Item -ItemType Directory -Force -Path $Target | Out-Null
$commit = (git -C $repoRoot rev-parse --short HEAD 2>$null)

foreach ($name in $Skills) {
    $from = Join-Path $source $name
    $to = Join-Path $Target $name

    if (Test-Path -LiteralPath $to) {
        $ours = Test-Path -LiteralPath (Join-Path $to $marker)
        if (-not $ours -and -not $Force) {
            Write-Warning "$to exists and was not installed by this script; left alone. Use -Force to replace it."
            continue
        }
        Remove-Item -LiteralPath $to -Recurse -Force -Confirm:$false
    }

    Copy-Item -LiteralPath $from -Destination $to -Recurse
    # Tests and caches are for developing the skill, not for using it.
    Get-ChildItem -LiteralPath $to -Recurse -Directory -Force |
        Where-Object { $_.Name -in @('tests', '__pycache__', '.pytest_cache') } |
        Sort-Object { $_.FullName.Length } -Descending |
        ForEach-Object { if (Test-Path -LiteralPath $_.FullName) { Remove-Item -LiteralPath $_.FullName -Recurse -Force -Confirm:$false } }

    Set-Content -LiteralPath (Join-Path $to $marker) -Value "Installed from $repoRoot at $commit on $(Get-Date -Format s)"
    "Installed $name -> $to"
}

"Restart Claude Code (or start a new session) to load the skills."
