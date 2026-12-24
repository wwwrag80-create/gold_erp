# هل يعمل توقيع الشهادة قبل أن يشتريها صاحب البرنامج؟ (5.12.98) — بشهادة فحصٍ
# مؤقتة على خادم البناء وحده:
#   1) Inno Setup يستدعي sign.ps1 بنفسه فيخرج ملف التثبيت موقّعاً ومؤرَّخاً
#   2) وختم المدير (رابط السحابة) على ملفٍ موقّع لا يفسد توقيعه في ويندوز
# ويترك الملف الموقّع المختوم في -Out ليُثبَّت في الخطوة التالية.
param([Parameter(Mandatory = $true)][string]$Setup,
      [Parameter(Mandatory = $true)][string]$Out)
$tmp = Join-Path $env:RUNNER_TEMP "sign proof"      # بمسافةٍ عمداً
New-Item -ItemType Directory -Force $tmp | Out-Null
$c = New-SelfSignedCertificate -Type CodeSigningCert -Subject "CN=gold-erp-ci-test" -CertStoreLocation Cert:\CurrentUser\My
Export-Certificate -Cert $c -FilePath "$tmp\t.cer" | Out-Null
Import-Certificate -FilePath "$tmp\t.cer" -CertStoreLocation Cert:\LocalMachine\Root | Out-Null
$ok = $true
try {
  $env:SIGN_THUMB = $c.Thumbprint
  # 1) كما في خطوة «ملف التثبيت الواحد» تماماً — على ملف تثبيتٍ صغير
  @"
[Setup]
AppName=t
AppVersion=1
DefaultDirName={tmp}\t
OutputDir=$tmp
OutputBaseFilename=mini
SignTool=owner
SignedUninstaller=yes
"@ | Set-Content -Encoding utf8BOM "$tmp\mini.iss"
  $iscc = Join-Path ${env:ProgramFiles(x86)} "Inno Setup 6\ISCC.exe"
  & $iscc /Q "/Sowner=pwsh -NoProfile -File `$q$PSScriptRoot\sign.ps1`$q `$f" "$tmp\mini.iss"
  $s = Get-AuthenticodeSignature "$tmp\mini.exe"
  if ($s.Status -eq "Valid" -and $s.TimeStamperCertificate) { Write-Host "✔ Inno Setup signs through sign.ps1, with a timestamp" }
  else { Write-Host "✘ Inno signing: $($s.Status) $($s.StatusMessage)"; $ok = $false }

  # 2) التوقيع ثم الختم كما يفعله زرّ المدير — بقيمٍ وهمية للفحص وحده
  Copy-Item $Setup "$tmp\tosign.exe"
  & "$PSScriptRoot\sign.ps1" "$tmp\tosign.exe"
  if ($LASTEXITCODE -ne 0) { $ok = $false }
  $env:PROOF_IN = "$tmp\tosign.exe"; $env:PROOF_OUT = $Out
  python -c "import os; from services import customer_setup as cs, update_sign as us, p256; cs.stamp(os.environ['PROOF_IN'], os.environ['PROOF_OUT'], 'https://ci-placeholder.example', 'sb_publishable_ci_placeholder', 'https://ci-updates.example', us._b64(p256.public_bytes(20261224)))"
  if ($LASTEXITCODE -ne 0) { $ok = $false }
  $a = (Get-AuthenticodeSignature "$tmp\tosign.exe").Status
  $b = (Get-AuthenticodeSignature $Out).Status
  if ($a -eq "Valid" -and $b -eq "Valid") { Write-Host "✔ signed installer stays valid after the owner's stamp" }
  else { Write-Host "✘ signature: signed=$a, after the stamp=$b"; $ok = $false }
} finally {
  Remove-Item Env:\SIGN_THUMB, Env:\PROOF_IN, Env:\PROOF_OUT -ErrorAction SilentlyContinue
  Remove-Item "Cert:\LocalMachine\Root\$($c.Thumbprint)", "Cert:\CurrentUser\My\$($c.Thumbprint)" -Force -ErrorAction SilentlyContinue
  Remove-Item $tmp -Recurse -Force -ErrorAction SilentlyContinue
}
if (-not $ok) { exit 1 }
exit 0
