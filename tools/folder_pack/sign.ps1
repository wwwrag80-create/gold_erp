# يوقّع ملفاتٍ بشهادة صاحب البرنامج (5.12.98) — وبلا شهادةٍ لا يفعل شيئاً
#
# الشهادة في مخزن ويندوز على خادم البناء، و SIGN_THUMB بصمتها. تضعها خطوة
# «شهادة التوقيع» في desktop-folder.yml من أسرار المستودع إن وُجدت.
# أسماء الملفات وحدها بلا اسم خانة: وإلا أُخذ أولها بصمةً
[CmdletBinding(PositionalBinding = $false)]
param([string]$Thumb = $env:SIGN_THUMB,
      [Parameter(ValueFromRemainingArguments = $true)][string[]]$Files)
if (-not $Thumb) { Write-Host "signing: no certificate - left unsigned"; exit 0 }
$tool = Get-ChildItem "${env:ProgramFiles(x86)}\Windows Kits\10\bin\*\x64\signtool.exe" -ErrorAction SilentlyContinue |
  Sort-Object FullName | Select-Object -Last 1
if (-not $tool) { Write-Host "✘ signtool not found"; exit 1 }
# التوقيع المؤرَّخ يبقى صالحاً بعد انتهاء الشهادة — وخادم التاريخ قد يتعثّر فيُعاد
$clocks = "http://timestamp.digicert.com", "http://ts.ssl.com", "http://timestamp.sectigo.com"
foreach ($f in $Files) {
  $done = $false
  foreach ($c in $clocks) {
    & $tool.FullName sign /sha1 $Thumb /fd sha256 /d "Gold ERP" /tr $c /td sha256 $f
    if ($LASTEXITCODE -eq 0) { $done = $true; break }
  }
  if (-not $done) { Write-Host "✘ signing failed: $f"; exit 1 }
}
exit 0
