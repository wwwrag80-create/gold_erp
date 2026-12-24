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

[Languages]
Name: "ar"; MessagesFile: "compiler:Default.isl"

[LangOptions]
LanguageName=العربية
LanguageID=$0401
RightToLeft=yes

[Messages]
WinVersionTooLowError=هذا البرنامج يحتاج ويندوز 10 أو 11.%n%nويندوز على هذا الجهاز أقدم من ذلك — حدّثه ثم أعد التثبيت.
WindowsVersionNotSupported=هذا البرنامج يحتاج ويندوز 10 أو 11.%n%nويندوز على هذا الجهاز أقدم من ذلك — حدّثه ثم أعد التثبيت.
SetupAppTitle=تثبيت
SetupWindowTitle=تثبيت - %1
UninstallAppTitle=إزالة
UninstallAppFullTitle=إزالة %1
ButtonBack=&السابق
ButtonNext=&التالي
ButtonInstall=&تثبيت
ButtonOK=موافق
ButtonCancel=إلغاء
ButtonYes=&نعم
ButtonYesToAll=نعم للكل
ButtonNo=&لا
ButtonNoToAll=لا للكل
ButtonFinish=&إنهاء
ButtonBrowse=&استعراض...
ExitSetupTitle=إنهاء التثبيت
ExitSetupMessage=لم يكتمل التثبيت. إن خرجت الآن فلن يُثبَّت البرنامج.%n%nيمكنك تشغيل ملف التثبيت مرة أخرى لاحقاً.%n%nهل تريد الخروج؟
WizardReady=جاهز للتثبيت
ReadyLabel1=سيُثبَّت [name] على هذا الجهاز، ويوضع اختصاره على سطح المكتب.
ReadyLabel2a=اضغط «تثبيت» للمتابعة.
ReadyLabel2b=اضغط «تثبيت» للمتابعة.
ReadyMemoDir=مكان البرنامج:
WizardPreparing=التحضير للتثبيت
PreparingDesc=يجري التحضير لتثبيت [name] على هذا الجهاز.
ApplicationsFound=البرنامج مفتوحٌ الآن. يُستحسن أن يُغلق تلقائياً ليكتمل التثبيت.
ApplicationsFound2=البرنامج مفتوحٌ الآن. يُستحسن أن يُغلق تلقائياً ليكتمل التثبيت، ويمكنك فتحه بعد الانتهاء.
CloseApplications=&أغلق البرنامج تلقائياً
DontCloseApplications=&لا تغلقه
ErrorCloseApplications=تعذّر إغلاق البرنامج تلقائياً. أغلقه بنفسك ثم اضغط «التالي».
WizardInstalling=جارٍ التثبيت
InstallingLabel=انتظر قليلاً حتى يُثبَّت [name] على هذا الجهاز.
StatusClosingApplications=إغلاق البرنامج المفتوح...
StatusCreateDirs=إنشاء المجلدات...
StatusExtractFiles=نسخ ملفات البرنامج...
StatusCreateIcons=إنشاء الاختصارات...
StatusCreateIniEntries=حفظ الإعدادات...
StatusCreateRegistryEntries=حفظ الإعدادات...
StatusRegisterFiles=تسجيل الملفات...
StatusSavingUninstall=حفظ معلومات الإزالة...
StatusRunProgram=إنهاء التثبيت...
StatusRestartingApplications=إعادة تشغيل البرنامج...
StatusRollback=التراجع عن التغييرات...
FinishedHeadingLabel=اكتمل التثبيت
FinishedLabelNoIcons=تم تثبيت [name] على هذا الجهاز.
FinishedLabel=تم تثبيت [name] على هذا الجهاز.%n%nتجده على سطح المكتب باسم «نظام محاسبة الذهب».
ClickFinish=اضغط «إنهاء» للخروج.
RunEntryExec=تشغيل %1
ConfirmUninstall=هل تريد إزالة %1 من هذا الجهاز؟%n%nبياناتك لن تُحذف — تبقى في مجلد البيانات كما هي.
UninstallStatusLabel=انتظر قليلاً حتى تُزال %1 من هذا الجهاز.
UninstalledAll=أُزيل %1 من هذا الجهاز. بياناتك باقية كما هي.
UninstalledMost=اكتملت إزالة %1.%n%nبعض الملفات لم تُحذف ويمكنك حذفها بنفسك.
UninstallOpenError=تعذّر فتح الملف "%1". لا يمكن الإزالة.
UninstallNotFound=الملف "%1" غير موجود. لا يمكن الإزالة.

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
const
  StampMagic = 'GOLDERPSTAMPv001';
  StampTail = 24;
  MaxPayload = 4096;
  OpenReadShared = $0040;   { fmOpenRead or fmShareDenyNone }

{ البناء المناسب لهذا الجهاز. و/BUILD=x86 للفحص وحده }
function Use64: Boolean;
begin
  Result := IsX64Compatible and
    (CompareText(ExpandConstant('{param:BUILD|auto}'), 'x86') <> 0);
end;

function DefDir(Param: String): String;
begin
  if DirExists('D:\TreeSoft_System') then
    Result := 'D:\TreeSoft_System\Program'
  else
    Result := ExpandConstant('{localappdata}\JadeiteERP\Program');
end;

{ الختم في آخر ملف التثبيت: <النص> + طوله (8 hex) + StampMagic }
function ReadStamp(var Payload: AnsiString): Boolean;
var
  F: TFileStream;
  Tail: AnsiString;
  Size: Int64;
  N: Integer;
begin
  Result := False;
  Payload := '';
  try
    F := TFileStream.Create(ExpandConstant('{srcexe}'), OpenReadShared);
    try
      Size := F.Size;
      if Size > StampTail then
      begin
        SetLength(Tail, StampTail);
        F.Seek(Size - StampTail, 0);
        F.ReadBuffer(Tail, StampTail);
        if Copy(Tail, 9, 16) = StampMagic then
        begin
          N := StrToIntDef('$' + Copy(Tail, 1, 8), -1);
          if (N > 0) and (N <= MaxPayload) and (N + StampTail < Size) then
          begin
            SetLength(Payload, N);
            F.Seek(Size - StampTail - N, 0);
            F.ReadBuffer(Payload, N);
            Result := True;
          end;
        end;
      end;
    finally
      F.Free;
    end;
  except
    Log('stamp: ' + GetExceptionMessage);
    Result := False;
  end;
end;

function StampValue(const P: String; const Key: String): String;
var
  S: String;
  I: Integer;
begin
  Result := '';
  S := #10 + P;
  I := Pos(#10 + Key, S);
  if I = 0 then
    Exit;
  S := Copy(S, I + 1 + Length(Key), Length(S));
  I := Pos(#10, S);
  if I > 0 then
    S := Copy(S, 1, I - 1);
  Result := Trim(S);
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  P: AnsiString;
  Dir, EnvFile, SrcFile, U: String;
begin
  if CurStep = ssInstall then
    if Use64 then
      Log('build: x64')
    else
      Log('build: x86');
  if CurStep <> ssPostInstall then
    Exit;
  if not ReadStamp(P) then
  begin
    Log('stamp: none (connection settings not included)');
    Exit;
  end;
  Dir := ExpandConstant('{userappdata}\JadeiteERP');
  ForceDirectories(Dir);
  EnvFile := Dir + '\cloud_public.env';
  if FileExists(EnvFile) then
    Log('stamp: cloud_public.env exists - kept')
  else if SaveStringToFile(EnvFile, P, False) then
    Log('stamp: cloud_public.env written')
  else
    Log('stamp: cloud_public.env NOT written');
  U := StampValue(P, 'UPDATE_URL=');
  SrcFile := Dir + '\update_source.json';
  if (Pos('https://', U) = 1) and not FileExists(SrcFile) then
    if SaveStringToFile(SrcFile, '{"url": "' + U + '"}', False) then
      Log('stamp: update_source.json written');
  { المفتاح العام لتوقيع التحديثات: يُكتب دائماً - ملف تثبيتٍ جديد من صاحب
    البرنامج هو طريق تغيير المفتاح إن ضاع }
  U := StampValue(P, 'UPDATE_KEY=');
  if Length(U) = 88 then
    if SaveStringToFile(Dir + '\update_keys.json', '{"keys": ["' + U + '"]}', False) then
      Log('stamp: update_keys.json written');
end;
