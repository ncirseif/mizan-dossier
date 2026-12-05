# Saif only: merge a member zip into the project, safely.
#   powershell -ExecutionPolicy Bypass -File scripts\merge.ps1 -Zip C:\Users\...\mizan-B-2200.zip -Member B
# 1) commits the current state (rollback point)  2) checks the zip only contains the member's folders
# 3) replaces those folders  4) runs the tests  5) commits "merge <Member>"  — red tests => automatic rollback
param(
    [Parameter(Mandatory = $true)][string]$Zip,
    [Parameter(Mandatory = $true)][ValidateSet("B", "C", "D", "E")][string]$Member,
    [switch]$KeepIfRed   # keep the merge even if tests fail (only near the deadline, to fix by hand)
)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

$allowed = @{
    "B" = @("app/dossiers/", "tests/dossiers/", "REQUESTS-B.md")
    "C" = @("app/agent/", "tests/agent/", "REQUESTS-C.md")
    "D" = @("app/ui/", "tests/ui/", "REQUESTS-D.md")
    "E" = @("pitch/")
}
$folders = @{ "B" = @("app\dossiers", "tests\dossiers"); "C" = @("app\agent", "tests\agent");
              "D" = @("app\ui", "tests\ui"); "E" = @("pitch") }

if (-not (Test-Path ".git")) { git init -q }
git config core.autocrlf false; git config core.safecrlf false   # no line-ending warnings
cmd /c "git rev-parse --verify HEAD >nul 2>nul"
if ($LASTEXITCODE -ne 0) { git add -A; git commit -q -m "initial" }
git add -A; git commit -q -m "before merge $Member ($(Split-Path $Zip -Leaf))" 2>$null

$tmp = Join-Path $env:TEMP ("mizan-merge-" + [guid]::NewGuid().ToString("N"))
Expand-Archive -Path $Zip -DestinationPath $tmp
$files = Get-ChildItem $tmp -Recurse -File | ForEach-Object { $_.FullName.Substring($tmp.Length + 1).Replace('\', '/') }
$bad = $files | Where-Object { $f = $_; -not ($allowed[$Member] | Where-Object { $f.StartsWith($_) -or $f -eq $_ }) }
if ($bad) {
    Write-Host "REFUS : le zip de $Member contient des fichiers hors de ses dossiers :" -ForegroundColor Red
    $bad | ForEach-Object { Write-Host "   $_" }
    Write-Host "Demande-lui de mettre ces changements dans REQUESTS-$Member.md. Rien n'a ete modifie." -ForegroundColor Yellow
    Remove-Item -Recurse -Force $tmp
    exit 1
}
if ($files | Where-Object { $_ -match '(^|/)\.env$' }) { Write-Host "REFUS : .env dans le zip" -ForegroundColor Red; exit 1 }

foreach ($f in $folders[$Member]) {
    $src = Join-Path $tmp $f
    if (Test-Path $src) {
        if (Test-Path $f) { Remove-Item -Recurse -Force $f }
        $parent = Split-Path $f -Parent
        if ($parent -and -not (Test-Path $parent)) { New-Item -ItemType Directory -Force $parent | Out-Null }
        Copy-Item -Recurse $src $f
    }
}
$req = Join-Path $tmp "REQUESTS-$Member.md"
if (Test-Path $req) { Copy-Item $req "REQUESTS-$Member.md" -Force; Write-Host "A LIRE : REQUESTS-$Member.md" -ForegroundColor Yellow }
Remove-Item -Recurse -Force $tmp

Write-Host "Tests..." -ForegroundColor Cyan
& .\.venv\Scripts\python.exe -m pytest -q
if ($LASTEXITCODE -ne 0) {
    Write-Host "TESTS ROUGES apres la fusion de $Member." -ForegroundColor Red
    if ($KeepIfRed) {
        Write-Host "Fusion GARDEE (-KeepIfRed). Pour annuler : git reset --hard HEAD ; git clean -fd app tests pitch" -ForegroundColor Yellow
        exit 1
    }
    git reset -q --hard HEAD; git clean -q -fd app tests pitch
    Write-Host "Fusion ANNULEE automatiquement : le projet est revenu a l'etat d'avant." -ForegroundColor Yellow
    Write-Host "Renvoie a $Member le nom du test rouge ci-dessus ; il corrige et renvoie un zip." -ForegroundColor Yellow
    exit 1
}
git add -A; git commit -q -m "merge $Member ($(Split-Path $Zip -Leaf))"
Write-Host "Fusion de $Member OK et commitee. Teste le parcours dans le navigateur, puis : scripts\pack.ps1 -Member ALL" -ForegroundColor Green
