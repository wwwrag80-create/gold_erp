# يثبّت الملف الواحد صامتاً ببناءٍ بعينه (أو ما يختاره وحده)، ويفتح البرنامج،
# ثم يزيله — والبيانات باقية (لخوادم البناء)
param([string]$Setup, [string]$Build = "auto", [string]$Want, [string]$Ver)
New-Item -ItemType Directory -Force out | Out-Null
$app = if (Test-Path "D:\TreeSoft_System") { "D:\TreeSoft_System\Program" } else { "$env:LOCALAPPDATA\JadeiteERP\Program" }
$ok = $true
$p = Start-Process $Setup -ArgumentList "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/BUILD=$Build", "/LOG=`"$PWD\out\setup-$Build.log`"" -Wait -PassThru
if ($p.ExitCode -ne 0) { Write-Host "✘ setup exit $($p.ExitCode)"; Get-Content "out\setup-$Build.log" -Tail 40; exit 1 }
Select-String -Path "out\setup-$Build.log" -Pattern "build: " | ForEach-Object { Write-Host $_.Line }
if (-not (Test-Path "$app\gold_erp.exe")) { Write-Host "✘ not installed in $app"; exit 1 }
$about = "$PWD\out\about-$Build.json"
Start-Process "$app\gold_erp.exe" -ArgumentList "--about", "`"$about`"" -Wait
$j = Get-Content $about -Encoding UTF8 -Raw | ConvertFrom-Json
Write-Host ($j | ConvertTo-Json -Depth 4)
if ($j.version -ne $Ver) { Write-Host "✘ version $($j.version)"; $ok = $false }
if ($j.device -notmatch [regex]::Escape($Want)) { Write-Host "✘ expected $Want, got $($j.device)"; $ok = $false }
& "$PSScriptRoot\ci_gate.ps1" -Exe "$app\gold_erp.exe" -Tag "setup-$Build" -Want $Want
if ($LASTEXITCODE -ne 0) { $ok = $false }
$u = Get-ChildItem $app -Filter "unins*.exe" | Select-Object -First 1
Start-Process $u.FullName -ArgumentList "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART" -Wait
foreach ($s in 1..60) { if (-not (Test-Path "$app\gold_erp.exe")) { break }; Start-Sleep -Seconds 1 }
if (Test-Path "$app\gold_erp.exe") { Write-Host "✘ uninstall left the program"; $ok = $false }
if (-not $ok) { exit 1 }
Write-Host "✔ one setup file: build '$Build' installs, opens ($Want), uninstalls"
exit 0
