# يشغّل البرنامج المبني ويتأكد أن بوابته ظهرت، وبأي معمارية (لخوادم البناء)
param([string]$Exe, [string]$Tag, [string]$Want = "", [int]$Seconds = 120)
New-Item -ItemType Directory -Force out | Out-Null
$data = "$PWD\ci-data-$Tag"
$env:JADEITE_DATA_DIR = $data
$t0 = Get-Date
$p = Start-Process $Exe -PassThru
$log = $null; $shown = $false
foreach ($s in 1..($Seconds * 2)) {
  Start-Sleep -Milliseconds 500
  $log = Get-ChildItem $data -Recurse -Filter startup.log -ErrorAction SilentlyContinue | Select-Object -First 1
  if ($log -and ((Get-Content $log.FullName -Encoding UTF8 -Raw) -match "ظهرت البوابة")) { $shown = $true; break }
}
$secs = [math]::Round(((Get-Date) - $t0).TotalSeconds, 1)
Start-Sleep -Seconds 2
Get-Process gold_erp, QtWebEngineProcess -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
Start-Sleep -Seconds 2
$env:JADEITE_DATA_DIR = ""
$text = ""
if ($log) { Copy-Item $log.FullName "out\startup-$Tag.log" -Force; $text = Get-Content $log.FullName -Encoding UTF8 -Raw }
Write-Host $text
if (-not $shown) { Write-Host "✘ ${Tag}: gate not shown"; exit 1 }
if ($Want -and ($text -notmatch [regex]::Escape($Want))) { Write-Host "✘ ${Tag}: expected $Want"; exit 1 }
Write-Host "✔ ${Tag}: gate shown after $secs s"
exit 0
