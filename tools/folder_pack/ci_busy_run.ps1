# التثبيت والبرنامج مفتوح (5.12.105) — ما حدث عند صاحب البرنامج: رمز 5 في
# منتصف النسخ، والبرنامج مخفيٌّ بجوار الساعة.
#   -Old: ملف التثبيت السابق · -New: الجديد · -Ver: إصدار الجديد
#   -Fake: البرنامج الصغير (ci_fake_parts.ps1) لا البرنامج نفسه
param([Parameter(Mandatory = $true)][string]$Old, [Parameter(Mandatory = $true)][string]$New,
      [Parameter(Mandatory = $true)][string]$Ver, [switch]$Fake)
New-Item -ItemType Directory -Force out | Out-Null
$script:ok = $true
$app = if (Test-Path "D:\TreeSoft_System") { "D:\TreeSoft_System\Program" } else { "$env:LOCALAPPDATA\JadeiteERP\Program" }
function Say($good, $what, $log) {
  if ($good) { Write-Host "✔ $what" }
  else { Write-Host "✘ $what"; $script:ok = $false; if ($log) { Get-Content $log -Tail 40 -ErrorAction SilentlyContinue } }
}
function Run($exe, $log, [string[]]$more) {
  $a = @("/SILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/SP-", "/LOG=`"$PWD\out\$log`"") + $more
  $p = Start-Process $exe -ArgumentList $a -PassThru
  if (-not $p.WaitForExit(400000)) { $p.Kill(); return -99 }
  return $p.ExitCode
}
function Kill-All { Get-Process gold_erp, QtWebEngineProcess -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue; Start-Sleep -Seconds 2 }
function Files { (Get-ChildItem $app -Recurse -File | Where-Object Name -notlike "unins*" | ForEach-Object { $_.FullName.Substring($app.Length) + ":" + $_.Length } | Sort-Object) -join "|" }
function Leftover { @(Get-ChildItem $app -ErrorAction SilentlyContinue | Where-Object { $_.Name -match '\.(old|del)$' }).Count }
function Open-Program {
  $p = Start-Process "$app\gold_erp.exe" -PassThru
  foreach ($i in 1..120) { $p.Refresh(); if ($p.HasExited -or $p.MainWindowHandle -ne 0) { break }; Start-Sleep -Milliseconds 500 }
  Start-Sleep -Seconds 3
  return $p
}
Kill-All
$c = Run $Old "busy-old.log"
Say ($c -eq 0 -and (Test-Path "$app\gold_erp.exe")) "the previous version is installed (exit $c)" "out\busy-old.log"

# 1) البرنامج مفتوح، ووُوفق على إغلاقه: يُغلق ويكتمل التثبيت
$p = Open-Program
Say (-not $p.HasExited) "the program is open"
if ($Fake) { [void]$p.CloseMainWindow(); Start-Sleep -Seconds 2; $p.Refresh(); Say (-not $p.HasExited) "asked to close, it hides and keeps running" }
$t = Get-Date
$c = Run $New "busy-new.log" @("/CLOSEAPP=1")
$secs = [int]((Get-Date) - $t).TotalSeconds
Say ($c -eq 0) "installs although the program was open (exit $c, $secs s)" "out\busy-new.log"
$p.Refresh(); Say $p.HasExited "the old program was closed"
Say ((Leftover) -eq 0) "no leftovers of the old version"
if ($Fake) {
  Say ((Get-Content "$app\_internal\a_version.txt") -eq $Ver) "the new version is in place"
  Say (@(Get-ChildItem "$app\_internal\only_*").Count -eq 1) "files of the old version are gone"
}
Kill-All

# 2) ملفٌ مشغول ببرنامجٍ آخر لا يُغلق: يتوقف قبل أن يلمس شيئاً
$before = Files
$victim = Get-ChildItem "$app\_internal" -Recurse -Filter *.dll | Select-Object -First 1
$h = [IO.File]::Open($victim.FullName, "Open", "Read", "Read")
$c = Run $New "busy-held.log" @("/CLOSEAPP=1")
$h.Close()
Say ($c -ne 0) "a file held by another program: it stops (exit $c)" "out\busy-held.log"
Say ((Files) -eq $before) "and the installed program is untouched"

# 3) يتوقف في منتصف النسخ (القرص، إلغاء…): النسخة القديمة تعود كاملة.
#    مجلدٌ باسم آخر ملفٍّ يُنسخ يوقفه بعد أن نُسخ ما قبله
if ($Fake) {
  Remove-Item "$app\zz_last.txt" -Force
  New-Item -ItemType Directory "$app\zz_last.txt" | Out-Null
  $before = Files
  $c = Run $New "busy-mid.log" @("/CLOSEAPP=1")
  Say ($c -eq 5) "stopped in the middle of copying (exit $c)" "out\busy-mid.log"
  Say ((Files) -eq $before) "the old version is back, complete" "out\busy-mid.log"
  Select-String -Path "out\busy-mid.log" -Pattern "suppressed message box" -Context 0, 3 | Select-Object -First 1 | ForEach-Object { Write-Host $_ }
  Remove-Item "$app\zz_last.txt" -Recurse -Force
}
# ثم يكتمل بعد زوال السبب
$c = Run $New "busy-again.log" @("/CLOSEAPP=1")
Say ($c -eq 0 -and (Leftover) -eq 0) "and the next try completes (exit $c)" "out\busy-again.log"
$p = Open-Program
Say (-not $p.HasExited) "the program opens after all this"
Kill-All
$u = Get-ChildItem $app -Filter "unins*.exe" | Select-Object -First 1
if ($u) { Start-Process $u.FullName -ArgumentList "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART" -Wait; Start-Sleep -Seconds 3 }
if (-not $script:ok) { exit 1 }
exit 0
