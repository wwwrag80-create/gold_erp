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

; نسخة البرنامج القديمة تُنحّى جانباً في [Code] (SetAside) ولا تُحذف إلا بعد
; اكتمال الجديدة — فلا تبقى ملفات مكتباتٍ قديمة، ولا يتعطّل البرنامج إن توقف التثبيت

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

var
  OldDir: String;           { مجلد النسخة المنحّاة، ما دامت لم تُعَد ولم تُحذف }

{ يعيد النسخة القديمة مكانها: توقّف التثبيت قبل أن يكتمل }
procedure PutBack(const Dir: String);
begin
  if FileExists(Dir + '\{#AppExe}.old') then
  begin
    DeleteFile(Dir + '\{#AppExe}');
    RenameFile(Dir + '\{#AppExe}.old', Dir + '\{#AppExe}');
  end;
  if DirExists(Dir + '\_internal.old') then
  begin
    DelTree(Dir + '\_internal', True, True, True);
    if RenameFile(Dir + '\_internal.old', Dir + '\_internal') then
      Log('old program put back')
    else
      Log('old program NOT put back');
  end;
end;

{ ينحّي النسخة القديمة بإعادة تسميتها: لا ينجح وفيها ملفٌّ مفتوح — فلا يبدأ
  النسخ إلا وكل ملفاتها حرّة، ولا يُحذف منها شيء قبل اكتمال الجديدة }
function SetAside(const Dir: String): Boolean;
var
  I: Integer;
begin
  Result := True;
  DelTree(Dir + '\_internal.del', True, True, True);
  PutBack(Dir);                       { محاولةٌ سابقة انقطعت (كهرباء مثلاً) }
  if not DirExists(Dir + '\_internal') then
    Exit;
  Result := False;
  for I := 1 to 10 do
  begin
    if RenameFile(Dir + '\_internal', Dir + '\_internal.old') then
    begin
      OldDir := Dir;
      Result := True;
      Break;
    end;
    Pause;
  end;
  if Result and FileExists(Dir + '\{#AppExe}') then
    if not RenameFile(Dir + '\{#AppExe}', Dir + '\{#AppExe}.old') then
    begin
      PutBack(Dir);
      OldDir := '';
      Result := False;
    end;
end;

{ وُوفق على الإغلاق من قبل: الملف الصغير سأل العميل، أو تثبيتٌ صامت تماماً }
function Agreed: Boolean;
begin
  Result := (ExpandConstant('{param:CLOSEAPP|0}') = '1') or
    (WizardSilent and (Pos('/VERYSILENT', Uppercase(GetCmdTail)) > 0));
end;

{ قبل لمس أي ملف. نصٌّ غير فارغ يوقف التثبيت ويُعرض (ورمز الخروج 7) }
function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Dir: String;
begin
  Result := '';
  Dir := ExpandConstant('{app}');
  if ProgramOpen(Dir) then
  begin
    if not Agreed then
      if not AskClose then
      begin
        Result := 'لم يُغيَّر شيء: البرنامج ما زال مفتوحاً.' + #13#10#13#10 +
          'أغلقه ثم اضغط «السابق» وأعد التثبيت.';
        Exit;
      end;
    if not CloseProgram(Dir) then
    begin
      Result := 'لم يُغيَّر شيء: تعذّر إغلاق البرنامج.' + #13#10#13#10 +
        'أعد تشغيل الجهاز، ثم افتح ملف التثبيت قبل أن تفتح البرنامج.';
      Exit;
    end;
  end;
  if not SetAside(Dir) then
    Result := 'لم يُغيَّر شيء: بعض ملفات البرنامج القديم مشغولة.' + #13#10#13#10 +
      'أعد تشغيل الجهاز، ثم افتح ملف التثبيت قبل أن تفتح البرنامج.';
end;

procedure DeinitializeSetup;
begin
  if OldDir <> '' then
    PutBack(OldDir);
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  if CurStep = ssInstall then
    if Use64 then
      Log('build: x64')
    else
      Log('build: x86');
  if CurStep = ssPostInstall then
  begin
    WriteStampSettings;
    if OldDir <> '' then
    begin
      { اكتملت الجديدة: القديمة تُسمّى للحذف أولاً، فلا تُظنّ محاولةً منقطعة }
      RenameFile(OldDir + '\_internal.old', OldDir + '\_internal.del');
      DeleteFile(OldDir + '\{#AppExe}.old');
      DelTree(OldDir + '\_internal.del', True, True, True);
      OldDir := '';
    end;
  end;
end;
