# Pack your owned folders into dist\mizan-<Member>-<HHmm>.zip  (Windows PowerShell 5.1+)
#   powershell -ExecutionPolicy Bypass -File scripts\pack.ps1 -Member B
#   powershell -ExecutionPolicy Bypass -File scripts\pack.ps1 -Member ALL     (Saif: full project for the team)
param([Parameter(Mandatory = $true)][ValidateSet("A", "B", "C", "D", "E", "ALL")][string]$Member)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

$owned = @{
    "A" = @("app\core", "app\main.py", "app\seed_demo.py", "app\__init__.py", "tests\core", "tests\conftest.py",
            "tests\__init__.py", "docs", "scripts", "CLAUDE.md", "requirements.txt", ".env.example", ".gitignore",
            "README.md", "team", "demo")
    "B" = @("app\dossiers", "tests\dossiers", "REQUESTS-B.md")
    "C" = @("app\agent", "tests\agent", "REQUESTS-C.md")
    "D" = @("app\ui", "tests\ui", "REQUESTS-D.md")
    "E" = @("pitch")
}
$excludeDirs = @(".venv", "data", "dist", ".git", "__pycache__", ".pytest_cache", ".claude")

if ($Member -eq "ALL") {
    $items = Get-ChildItem -Force | Where-Object { $excludeDirs -notcontains $_.Name -and $_.Name -ne ".env" } |
             ForEach-Object { $_.Name }
} else { $items = $owned[$Member] }

$stamp = Get-Date -Format "HHmm"
$name = if ($Member -eq "ALL") { "mizan-full-$stamp" } else { "mizan-$Member-$stamp" }
$stage = Join-Path $env:TEMP "mizan-pack-$stamp-$Member"
if (Test-Path $stage) { Remove-Item -Recurse -Force $stage }
New-Item -ItemType Directory -Force $stage | Out-Null

foreach ($it in $items) {
    if (-not (Test-Path $it)) { continue }
    $src = Get-Item $it -Force
    if ($src.PSIsContainer) {
        Get-ChildItem $it -Recurse -File -Force | Where-Object {
            $rel = $_.FullName.Substring($root.Length + 1)
            -not ($excludeDirs | Where-Object { $rel -split '\\' -contains $_ }) -and $_.Name -ne ".env"
        } | ForEach-Object {
            $rel = $_.FullName.Substring($root.Length + 1)
            $dest = Join-Path $stage $rel
            New-Item -ItemType Directory -Force (Split-Path $dest) | Out-Null
            Copy-Item $_.FullName $dest
        }
    } else {
        $dest = Join-Path $stage $it
        New-Item -ItemType Directory -Force (Split-Path $dest) | Out-Null
        Copy-Item $src.FullName $dest
    }
}
$leak = Get-ChildItem $stage -Recurse -File | Select-String -Pattern "sk-ant-[A-Za-z0-9_\-]{20,}" -List
if ($leak) {
    Write-Host "STOP : une cle API semble presente dans :" -ForegroundColor Red
    $leak | ForEach-Object { Write-Host "   $($_.Path)" }
    Remove-Item -Recurse -Force $stage
    exit 1
}
New-Item -ItemType Directory -Force (Join-Path $root "dist") | Out-Null
$zip = Join-Path $root "dist\$name.zip"
if (Test-Path $zip) { Remove-Item $zip }
Compress-Archive -Path (Join-Path $stage "*") -DestinationPath $zip
Remove-Item -Recurse -Force $stage
Write-Host "OK -> $zip  (envoie ce fichier a Saif)" -ForegroundColor Green
