# برنامجٌ صغير يقوم مقام gold_erp.exe لفحص ملفّي التثبيت في دقائق (5.12.105)
#   ci_fake_parts.ps1 -Dir <مجلد العمل> -Web <مجلد الناتج> -Ver 9.9.9
# يسلك ما يعطّل التثبيت: يُطلب إغلاقه فيختفي ويبقى عاملاً (كالبرنامج بجوار
# الساعة ورابط المدير يعمل)، ومكتبةٌ من _internal محمّلةٌ فيه فملفّها مشغول.
param([Parameter(Mandatory = $true)][string]$Dir, [Parameter(Mandatory = $true)][string]$Web, [Parameter(Mandatory = $true)][string]$Ver)
New-Item -ItemType Directory -Force $Dir, $Web | Out-Null
$Dir = (Resolve-Path $Dir).Path; $Web = (Resolve-Path $Web).Path
$src = @'
using System; using System.IO; using System.Windows.Forms; using System.Runtime.InteropServices;
class P : Form {
  [DllImport("kernel32", CharSet = CharSet.Unicode, SetLastError = true)] static extern IntPtr LoadLibrary(string p);
  static string log = Path.Combine(Path.GetTempPath(), "fake_program.log");
  static void Say(string s) { File.AppendAllText(log, s + "\r\n"); }
  protected override void WndProc(ref Message m) {
    if (m.Msg == 0x11) { m.Result = IntPtr.Zero; return; }
    if (m.Msg == 0x16) return;
    base.WndProc(ref m);
  }
  protected override void OnFormClosing(FormClosingEventArgs e) { e.Cancel = true; Hide(); Say("hidden"); }
  [STAThread] static void Main() {
    string d = AppDomain.CurrentDomain.BaseDirectory;
    IntPtr h = LoadLibrary(d + "_internal\\libs\\busy.dll");
    Say("started " + (h != IntPtr.Zero));
    Application.Run(new P { Text = "fake program", Width = 420, Height = 200 });
  }
}
'@
$src | Set-Content -Encoding utf8 "$Dir\fake.cs"
& "$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319\csc.exe" /nologo /target:winexe /platform:anycpu "/out:$Dir\gold_erp.exe" "$Dir\fake.cs"
if ($LASTEXITCODE -ne 0) { Write-Host "✘ csc failed"; exit 1 }
$parts = "$Dir\parts-$Ver"
Remove-Item $parts -Recurse -Force -ErrorAction SilentlyContinue
foreach ($d in "common\_internal\libs", "x64", "x86") { New-Item -ItemType Directory -Force "$parts\$d" | Out-Null }
$Ver | Set-Content -Encoding ascii "$parts\common\_internal\a_version.txt"
# في جذر البرنامج، وآخر ما يُنسخ من المشترك: يُستعمل لإيقاف النسخ في منتصفه
if ($Ver -ne "9.9.8") { $Ver | Set-Content -Encoding ascii "$parts\common\zz_last.txt" }
"only in $Ver" | Set-Content -Encoding ascii "$parts\common\_internal\only_$Ver.txt"
Copy-Item "$env:WINDIR\System32\version.dll" "$parts\common\_internal\libs\busy.dll"
foreach ($d in "x64", "x86") { Copy-Item "$Dir\gold_erp.exe" "$parts\$d\gold_erp.exe" }
$iscc = Join-Path ${env:ProgramFiles(x86)} "Inno Setup 6\ISCC.exe"
& $iscc /Q "/DMyVersion=$Ver" "/DParts=$parts" "/DOutDir=$Web" "$PSScriptRoot\setup.iss"
if ($LASTEXITCODE -ne 0) { Write-Host "✘ ISCC failed (setup.iss)"; exit 1 }
exit 0
