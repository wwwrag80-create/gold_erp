# «رابط البرنامج» كما يفتحه العميل (5.12.103): الملف الصغير المختوم يقرأ آخر
# إصدار، وينزّله، ويطابق بصمته، ويكتب إعدادات الاتصال، ويثبّته.
#   -Dir: مجلدٌ فيه Gold_ERP_Setup_<v>.exe و Gold_ERP_Online.exe — يُخدم محلياً
#   -Show: ويُجرَّب بنافذته أيضاً (صور للمراجعة) ويجب أن يفتح البرنامج بعده
param([Parameter(Mandatory = $true)][string]$Dir, [string]$Ver, [switch]$Show)
New-Item -ItemType Directory -Force out | Out-Null
$ok = $true
$app = if (Test-Path "D:\TreeSoft_System") { "D:\TreeSoft_System\Program" } else { "$env:LOCALAPPDATA\JadeiteERP\Program" }
$seed = Join-Path $env:APPDATA "JadeiteERP"
$envf = Join-Path $seed "cloud_public.env"; $srcf = Join-Path $seed "update_source.json"
$Dir = (Resolve-Path $Dir).Path
$stamped = "$env:RUNNER_TEMP\online_stamped.exe"
$latest = Join-Path $Dir "Gold_ERP_latest.txt"
$good = Get-Content $latest
function Drop {
  Get-Process gold_erp, QtWebEngineProcess -ErrorAction SilentlyContinue | Stop-Process -Force
  $u = Get-ChildItem $app -Filter "unins*.exe" -ErrorAction SilentlyContinue | Select-Object -First 1
  if ($u) { Start-Process $u.FullName -ArgumentList "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART" -Wait }
  foreach ($s in 1..60) { if (-not (Test-Path "$app\gold_erp.exe")) { break }; Start-Sleep -Seconds 1 }
  Remove-Item $envf, $srcf -ErrorAction SilentlyContinue
}
$env:PROOF_IN = Join-Path $Dir "Gold_ERP_Online.exe"; $env:PROOF_OUT = $stamped
python -c "import os; from services import customer_setup as cs; cs.stamp(os.environ['PROOF_IN'], os.environ['PROOF_OUT'], 'https://ci-placeholder.example', 'sb_publishable_ci_placeholder', 'https://ci-updates.example')"
if ($LASTEXITCODE -ne 0) { exit 1 }
"online installer: {0:N1} MB" -f ((Get-Item $stamped).Length / 1MB)
$web = Start-Process python -ArgumentList "-m", "http.server", "8123", "--bind", "127.0.0.1", "-d", "`"$Dir`"" -PassThru -WindowStyle Hidden
try {
  Start-Sleep -Seconds 3
  $base = "/BASE=http://127.0.0.1:8123/"
  Drop
  # 1) بصمةٌ لا تطابق: لا يُشغَّل ما نُزِّل ولا يُثبَّت شيء
  @($good[0], ("0" * 64), $good[2]) | Set-Content -Encoding ascii $latest
  $p = Start-Process $stamped -ArgumentList "/VERYSILENT", "/SUPPRESSMSGBOXES", $base, "/LOG=`"$PWD\out\online-bad.log`"" -Wait -PassThru
  if ($p.ExitCode -ne 0 -and -not (Test-Path "$app\gold_erp.exe")) { Write-Host "✔ a file that does not match its hash is refused (exit $($p.ExitCode))" }
  else { Write-Host "✘ wrong hash: exit $($p.ExitCode)"; Get-Content out\online-bad.log -Tail 30; $ok = $false }
  $good | Set-Content -Encoding ascii $latest
  # 2) صامتاً: يُنزَّل ويُثبَّت وتُكتب الإعدادات
  Drop
  $p = Start-Process $stamped -ArgumentList "/VERYSILENT", "/SUPPRESSMSGBOXES", $base, "/LOG=`"$PWD\out\online.log`"" -Wait -PassThru
  if ($p.ExitCode -ne 0) { Write-Host "✘ online exit $($p.ExitCode)"; Get-Content out\online.log -Tail 40; $ok = $false }
  if (-not (Test-Path "$app\gold_erp.exe")) { Write-Host "✘ not installed in $app"; Get-Content out\online.log -Tail 40; $ok = $false }
  if (-not ((Get-Content $envf -Raw -ErrorAction SilentlyContinue) -match "ci-placeholder")) { Write-Host "✘ cloud_public.env not written"; $ok = $false }
  if (-not ((Get-Content $srcf -Raw -ErrorAction SilentlyContinue) -match "ci-updates")) { Write-Host "✘ update_source.json not written"; $ok = $false }
  if ($Ver) {
    Start-Process "$app\gold_erp.exe" -ArgumentList "--about", "`"$PWD\out\about_online.json`"" -Wait
    $j = Get-Content out\about_online.json -Encoding UTF8 -Raw | ConvertFrom-Json
    if ($j.version -ne $Ver) { Write-Host "✘ version $($j.version)"; $ok = $false }
    if (-not ($j.cloud.url -and $j.cloud.key)) { Write-Host "✘ installed program does not see the settings"; $ok = $false }
  }
  if ($ok) { Write-Host "✔ the small file downloads, verifies and installs the full program with its settings" }
  # 3) بنافذته كما يراها العميل
  if ($Show) {
    Drop
    Add-Type -AssemblyName System.Windows.Forms, System.Drawing
    function Shot($name) {
      $r = [System.Windows.Forms.Screen]::PrimaryScreen.Bounds
      $b = New-Object System.Drawing.Bitmap $r.Width, $r.Height
      $g = [System.Drawing.Graphics]::FromImage($b)
      $g.CopyFromScreen($r.Location, [System.Drawing.Point]::Empty, $r.Size)
      $b.Save("$PWD\out\$name.png")
      # وصورةٌ مضغوطة في السجلّ نفسه — تُراجَع بلا تنزيل المرفقات
      if ($name -in "online-1-ready", "online-4-ask", "online-4-after", "online-5-held") {
        $m = New-Object System.IO.MemoryStream
        $b.Save($m, [System.Drawing.Imaging.ImageFormat]::Jpeg)
        Write-Host ("IMG {0} {1}" -f $name, [Convert]::ToBase64String($m.ToArray()))
      }
      $g.Dispose(); $b.Dispose()
    }
    $p = Start-Process $stamped -ArgumentList $base, "/LOG=`"$PWD\out\online-ui.log`"" -PassThru
    Start-Sleep -Seconds 6
    Shot "online-1-ready"
    $sh = New-Object -ComObject WScript.Shell
    $w = Get-Process | Where-Object { $_.MainWindowTitle -and $_.ProcessName -like "online_stamped*" } | Select-Object -First 1
    if ($w) { [void]$sh.AppActivate($w.Id) }
    Start-Sleep -Milliseconds 500
    [System.Windows.Forms.SendKeys]::SendWait("{ENTER}")
    foreach ($i in 1..6) { Start-Sleep -Milliseconds 700; Shot "online-2-step$i" }
    $done = $p.WaitForExit(300000)
    Start-Sleep -Seconds 4
    Shot "online-3-after"
    $run = Get-Process gold_erp -ErrorAction SilentlyContinue
    if ($done -and $run) { Write-Host "✔ with its window: installs and opens the program" }
    else { Write-Host "✘ with its window: finished=$done running=$([bool]$run)"; Get-Content out\online-ui.log -Tail 40; $ok = $false }
    # 4) والبرنامج مفتوح (5.12.105): يسأل قبل التنزيل، ثم يغلقه ويثبّت ويفتحه
    function Press($p) {
      $sh = New-Object -ComObject WScript.Shell
      $w = Get-Process | Where-Object { $_.MainWindowTitle -and $_.ProcessName -like "online_stamped*" } | Select-Object -First 1
      if ($w) { [void]$sh.AppActivate($w.Id) }
      Start-Sleep -Milliseconds 500
      [System.Windows.Forms.SendKeys]::SendWait("{ENTER}")
    }
    $was = @(Get-Process gold_erp -ErrorAction SilentlyContinue)[0]
    $p = Start-Process $stamped -ArgumentList $base, "/LOG=`"$PWD\out\online-open.log`"" -PassThru
    Start-Sleep -Seconds 6
    Press $p
    Start-Sleep -Seconds 4
    Shot "online-4-ask"
    $still = -not $was.HasExited
    [System.Windows.Forms.SendKeys]::SendWait("{ENTER}")
    $done = $p.WaitForExit(300000)
    Start-Sleep -Seconds 4
    $run = @(Get-Process gold_erp -ErrorAction SilentlyContinue)[0]
    if ($still -and $done -and $was.HasExited -and $run -and $run.Id -ne $was.Id) { Write-Host "✔ program open: asks first, then closes it, installs and opens it again" }
    else { Write-Host "✘ program open: asked-first=$still finished=$done closed=$($was.HasExited) reopened=$([bool]$run)"; Shot "online-4-after"; Get-Content out\online-open.log -Tail 40; $ok = $false }
    # 5) وملفٌّ لا يتحرّر: رسالةٌ واضحة، والبرنامج المثبَّت كما هو
    Get-Process gold_erp -ErrorAction SilentlyContinue | Stop-Process -Force
    Start-Sleep -Seconds 2
    $dll = Get-ChildItem "$app\_internal" -Recurse -Filter *.dll | Select-Object -First 1
    $h = [IO.File]::Open($dll.FullName, "Open", "Read", "Read")
    $p = Start-Process $stamped -ArgumentList $base, "/LOG=`"$PWD\out\online-held.log`"" -PassThru
    Start-Sleep -Seconds 6
    Press $p
    foreach ($i in 1..60) { Start-Sleep -Seconds 1; if (Select-String -Path out\online-held.log -Pattern "online: setup exit" -Quiet) { break } }
    Start-Sleep -Seconds 2
    Shot "online-5-held"
    $h.Close()
    if ((Select-String -Path out\online-held.log -Pattern "online: setup exit 7" -Quiet) -and (Test-Path "$app\gold_erp.exe") -and (Test-Path $dll.FullName)) { Write-Host "✔ a file stays busy: a clear message, and the installed program is untouched" }
    else { Write-Host "✘ busy file"; Get-Content out\online-held.log -Tail 40; $ok = $false }
    Get-Process online_stamped* -ErrorAction SilentlyContinue | Stop-Process -Force
  }
} finally {
  $good | Set-Content -Encoding ascii $latest
  Drop
  Stop-Process -Id $web.Id -Force -ErrorAction SilentlyContinue
  Remove-Item Env:\PROOF_IN, Env:\PROOF_OUT, $stamped -ErrorAction SilentlyContinue
}
if (-not $ok) { exit 1 }
exit 0
