; ملف التثبيت الواحد لعميلٍ جديد (5.12.37) — Inno Setup 6.3 أو أحدث
;
;   ISCC /DMyVersion=5.12.97 /DParts=<مجلد الأجزاء> /DOutDir=<مجلد> setup.iss
;
; * **أي جهاز ويندوز** (5.12.97): الملف الواحد يحمل بناءين ويختار وحده —
;   ويندوز 64-بت (Intel/AMD، وARM في ويندوز 11) ← بناء 64، وما سواه
;   (32-بت، وARM في ويندوز 10) ← بناء 32. و`Parts` فيه ثلاثة مجلدات يصنعها
;   tools/ci_setup_parts.py: common (المشترك) · x64 · x86 — فلا يتكرّر المشترك.
; * يثبّت نسخة المجلد (dist\gold_erp) لهذا المستخدم بلا صلاحيات مدير:
;   D:\TreeSoft_System\Program إن وُجد D:\TreeSoft_System (كما INSTALL.bat)،
;   وإلا %LOCALAPPDATA%\JadeiteERP\Program.
; * اختصار «نظام محاسبة الذهب» على سطح المكتب وفي قائمة ابدأ، ثم يفتح البرنامج.
; * البيانات لا تُمسّ: تبقى في D:\TreeSoft_System\Data (أو %APPDATA%\TreeSoft)،
;   والإزالة تحذف البرنامج وحده.
; * «الختم»: برنامج المدير (services/customer_setup.py) يُلحق بآخر هذا الملف
;   رابط السحابة والمفتاح العام؛ فيكتبهما المثبّت في
;   %APPDATA%\JadeiteERP\cloud_public.env (إن لم يوجد) — فيدخل العميل بحسابه.
;   ملفٌّ بلا ختم يثبّت البرنامج نفسه ولا يكتب شيئاً.

#ifndef MyVersion
  #error "MyVersion غير محدَّد: ISCC /DMyVersion=x.y.z"
#endif
#ifndef Parts
  #define Parts AddBackslash(SourcePath) + "..\..\dist\parts"
#endif
#ifndef OutDir
  #define OutDir AddBackslash(SourcePath) + "..\..\dist\setup"
#endif
#define AppName "نظام محاسبة الذهب"
#define AppExe "gold_erp.exe"

[Setup]
; هوية ثابتة للبرنامج في ويندوز — لا تُغيَّر أبداً (بها تُعرف الترقية والإزالة)
AppId={{C4374FDA-3F84-4D00-8221-FA3EB45F4418}
AppName={#AppName}
AppVersion={#MyVersion}
AppVerName={#AppName} {#MyVersion}
AppPublisher=TreeSoft
VersionInfoVersion={#MyVersion}
VersionInfoCompany=TreeSoft
VersionInfoDescription={#AppName} - Setup
VersionInfoProductName={#AppName}
DefaultDirName={code:DefDir}
DisableDirPage=yes
DisableProgramGroupPage=yes
DisableWelcomePage=yes
DisableReadyPage=no
AlwaysShowDirOnReadyPage=yes
PrivilegesRequired=lowest
; ويندوز 8.1 فأحدث (بايثون 3.11) — وما قبله تقال له رسالةٌ واضحة
MinVersion=6.3
ArchitecturesInstallIn64BitMode=x64compatible
CloseApplications=yes
RestartApplications=no
SetupIconFile={#SourcePath}..\..\assets\logo.ico
UninstallDisplayIcon={app}\{#AppExe}
UninstallDisplayName={#AppName}
OutputDir={#OutDir}
OutputBaseFilename=Gold_ERP_Setup_{#MyVersion}
#ifdef Sign
; بشهادة صاحب البرنامج إن وُجدت (tools/folder_pack/sign.ps1) — والمزيل معه
SignTool=owner
SignedUninstaller=yes
#endif
Compression=lzma2/ultra64
SolidCompression=yes
LZMAUseSeparateProcess=yes
WizardStyle=modern
ShowLanguageDialog=no
LanguageDetectionMethod=none
SetupLogging=yes

#include "arabic.iss"

[InstallDelete]
; نسخة البرنامج القديمة (لا البيانات): ملفات مكتباتٍ لم تعد مستعملة لا تبقى
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "{#Parts}\common\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "{#Parts}\x64\*"; DestDir: "{app}"; Check: Use64; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "{#Parts}\x86\*"; DestDir: "{app}"; Check: not Use64; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; WorkingDir: "{app}"
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\{#AppExe}"; WorkingDir: "{app}"

[Run]
Filename: "{app}\{#AppExe}"; Description: "تشغيل البرنامج الآن"; WorkingDir: "{app}"; Flags: nowait postinstall skipifsilent

[Code]
#include "common.iss"

{ البناء المناسب لهذا الجهاز. و/BUILD=x86 للفحص وحده }
function Use64: Boolean;
begin
  Result := IsX64Compatible and
    (CompareText(ExpandConstant('{param:BUILD|auto}'), 'x86') <> 0);
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  if CurStep = ssInstall then
    if Use64 then
      Log('build: x64')
    else
      Log('build: x86');
  if CurStep = ssPostInstall then
    WriteStampSettings;
end;
