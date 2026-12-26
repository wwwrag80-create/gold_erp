# يبني الملف الصغير «رابط البرنامج» وبجواره بصمته وبيان آخر إصدار (5.12.103)
#   build_online.ps1 -Dir <مجلدٌ فيه Gold_ERP_Setup_<v>.exe> -Ver <v>
param([Parameter(Mandatory = $true)][string]$Dir, [Parameter(Mandatory = $true)][string]$Ver)
$Dir = (Resolve-Path $Dir).Path
$iscc = Join-Path ${env:ProgramFiles(x86)} "Inno Setup 6\ISCC.exe"
if (-not (Test-Path $iscc)) { $iscc = (Get-Command ISCC.exe -ErrorAction Stop).Source }
$extra = @()
if ($env:SIGN_THUMB) { $extra = @("/DSign=1", "/Sowner=pwsh -NoProfile -File `$q$PSScriptRoot\sign.ps1`$q `$f") }
& $iscc /Q "/DMyVersion=$Ver" "/DOutDir=$Dir" @extra "$PSScriptRoot\online.iss"
if ($LASTEXITCODE -ne 0) { Write-Host "✘ ISCC failed (online.iss)"; exit 1 }
$n = "Gold_ERP_Online.exe"
$h = (Get-FileHash "$Dir\$n" -Algorithm SHA256).Hash.ToLower()
"$h  $n" | Set-Content -Encoding ascii "$Dir\$n.sha256"
$full = "Gold_ERP_Setup_$Ver.exe"
$fh = (Get-FileHash "$Dir\$full" -Algorithm SHA256).Hash.ToLower()
@($full, $fh, $Ver) | Set-Content -Encoding ascii "$Dir\Gold_ERP_latest.txt"
"{0}: {1:N1} MB  sha256 {2}" -f $n, ((Get-Item "$Dir\$n").Length / 1MB), $h
exit 0
