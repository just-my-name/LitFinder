<#
Remove the Windows Mark-of-the-Web (Zone.Identifier) from a downloaded/extracted
LitFinder folder.  Windows uses that mark to decide whether to show
"Open File - Security Warning" / trust prompt when launching run.bat or an exe.

Only run this on files you trust (e.g. a LitFinder archive you obtained from
its official source).  This does not code-sign anything and does not disable
SmartScreen / UAC.

Run:  powershell -NoProfile -ExecutionPolicy Bypass -File tools\unblock_files.ps1 -Path .

Or right-click the downloaded zip -> Properties -> Unblock before extracting.
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][string]$Path
)

$ErrorActionPreference = "Stop"
if (-not (Test-Path -LiteralPath $Path)) { throw "path not found: $Path" }
$resolved = (Resolve-Path -LiteralPath $Path).Path
$count = 0
$files = if (Test-Path -LiteralPath $resolved -PathType Leaf) {
    @(Get-Item -LiteralPath $resolved)
} else {
    @(Get-ChildItem -LiteralPath $resolved -Recurse -File)
}
foreach ($file in $files) {
    $zone = Get-Item -LiteralPath $file.FullName -Stream Zone.Identifier -ErrorAction SilentlyContinue
    if ($zone) {
        Unblock-File -LiteralPath $file.FullName
        $count++
    }
}
Write-Host "[LitFinder] Mark-of-the-Web removed from $count file(s) under: $resolved"
if ($count -eq 0) {
    Write-Host "[LitFinder] No Zone.Identifier streams were present."
}
