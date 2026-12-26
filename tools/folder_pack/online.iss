; ملف التثبيت الصغير «رابط البرنامج» (5.12.103) — Inno Setup 6.5 أو أحدث
;
;   ISCC /DMyVersion=5.12.103 /DOutDir=<مجلد> online.iss
;
; ملف التثبيت الكامل نحو 150 ميجا: كبيرٌ على واتساب. هذا نحو 3 ميجا، يرفعه
; برنامج المدير مختوماً (services/customer_setup.py) إلى مساحة تحديثاته ويعطيه
; **رابطاً قصيراً** يُرسل رسالةً نصية. يفتحه العميل على جهازه:
;   1) يقرأ `Gold_ERP_latest.txt` من صفحة النسخ: اسم آخر ملف تثبيت وبصمته
;   2) ينزّله ويطابق بصمته (SHA-256) — ما لا يطابق لا يُشغَّل
;   3) يكتب إعدادات الاتصال المختومة، ويثبّته، ويفتح البرنامج
; فالرابط واحدٌ دائماً ويثبّت آخر إصدار.
; `/BASE=<رابط المجلد>` لخوادم البناء وحدها: مكان الملفين عند الفحص.

#ifndef MyVersion
  #error "MyVersion غير محدَّد: ISCC /DMyVersion=x.y.z"
#endif
#ifndef OutDir
  #define OutDir AddBackslash(SourcePath) + "..\..\dist\setup"
#endif
#define Online
#define AppName "نظام محاسبة الذهب"
#define AppExe "gold_erp.exe"

[Setup]
AppId=Gold_ERP_Online
AppName={#AppName}
AppVersion={#MyVersion}
AppVerName={#AppName}
AppPublisher=TreeSoft
VersionInfoVersion={#MyVersion}
VersionInfoCompany=TreeSoft
VersionInfoDescription={#AppName} - Online Setup
VersionInfoProductName={#AppName}
; هذا الملف نفسه لا يُثبَّت ولا يُسجَّل في ويندوز — ما ينزّله هو الذي يُثبَّت
CreateAppDir=no
Uninstallable=no
DisableWelcomePage=yes
DisableReadyPage=no
DisableReadyMemo=yes
DisableFinishedPage=yes
PrivilegesRequired=lowest
MinVersion=6.3
SetupIconFile={#SourcePath}..\..\assets\logo.ico
OutputDir={#OutDir}
OutputBaseFilename=Gold_ERP_Online
#ifdef Sign
SignTool=owner
#endif
Compression=lzma2/ultra64
WizardStyle=modern
ShowLanguageDialog=no
LanguageDetectionMethod=none
SetupLogging=yes

#include "arabic.iss"

[Code]
#include "common.iss"

const
  LatestName = 'Gold_ERP_latest.txt';
  SetupPrefix = 'Gold_ERP_Setup_';
  SetupFile = 'Gold_ERP_Setup.exe';

var
  Page: TDownloadWizardPage;
  MayClose: Boolean;        { وافق العميل على إغلاق البرنامج المفتوح }

{ أماكن صفحة النسخ بالترتيب نفسه الذي في services/customer_setup.py (APIS) }
function Place(I: Integer): String;
begin
  Result := ExpandConstant('{param:BASE|}');
  if Result <> '' then
  begin
    if I > 0 then
      Result := '';
    Exit;
  end;
  case I of
    0: Result := 'https://github.com/wwwrag80-create/gold_erp_downloads/releases/download/desktop-folder/';
    1: Result := 'https://github.com/wwwrag80-create/gold_erp/releases/download/desktop-folder/';
  end;
end;

{ آخر ملف تثبيت منشور: رابطه وبصمته }
function FindLatest(var Url, Sha: String): Boolean;
var
  I: Integer;
  Base: String;
  L: TArrayOfString;
begin
  Result := False;
  I := 0;
  while not Result do
  begin
    Base := Place(I);
    if Base = '' then
      Exit;
    try
      DeleteFile(ExpandConstant('{tmp}\') + LatestName);
      DownloadTemporaryFile(Base + LatestName, LatestName, '', nil);
      if LoadStringsFromFile(ExpandConstant('{tmp}\') + LatestName, L) then
        if GetArrayLength(L) >= 2 then
        begin
          Url := Trim(L[0]);
          Sha := Lowercase(Trim(L[1]));
          if (Pos(SetupPrefix, Url) = 1) and (Pos('/', Url) = 0) and
             (Length(Sha) = 64) then
          begin
            Url := Base + Url;
            Result := True;
          end;
        end;
    except
      Log('latest: ' + IntToStr(I) + ' ' + GetExceptionMessage);
    end;
    I := I + 1;
  end;
end;

procedure InitializeWizard;
begin
  Page := CreateDownloadPage('تنزيل البرنامج',
    'يُنزَّل البرنامج الآن ثم يُثبَّت وحده — لا تغلق هذه النافذة.', nil);
  Page.ShowBaseNameInsteadOfUrl := True;
end;

function Fetch: Boolean;
var
  Url, Sha: String;
  Again: Boolean;
begin
  Result := False;
  Page.Clear;
  Page.Show;
  try
    repeat
      Again := False;
      try
        if not FindLatest(Url, Sha) then
          RaiseException('no setup file found');
        Page.Clear;
        Page.Add(Url, SetupFile, Sha);
        Page.Download;
        Log('online: downloaded ' + Url);
        Result := True;
      except
        Log('online: ' + GetExceptionMessage);
        if not Page.AbortedByUser then
          Again := SuppressibleMsgBox('لم يكتمل تنزيل البرنامج.' + #13#10#13#10 +
            'تأكّد من الإنترنت ثم اضغط «إعادة المحاولة».',
            mbError, MB_RETRYCANCEL, IDCANCEL) = IDRETRY;
      end;
    until not Again;
  finally
    Page.Hide;
  end;
end;

function NextButtonClick(CurPageID: Integer): Boolean;
begin
  Result := True;
  if CurPageID <> wpReady then
    Exit;
  { يُسأل قبل التنزيل لا بعده — والإغلاق نفسه بعد اكتمال التنزيل }
  MayClose := WizardSilent;
  if not MayClose then
    if ProgramOpen(DefDir('')) then
    begin
      MayClose := AskClose;
      Result := MayClose;
    end;
  if Result then
    Result := Fetch;
end;

{ الملف الذي أوقف التثبيت من سجلّه — ليُعرف السبب من صورة الشاشة }
function Reason(const LogFile: String): String;
var
  L: TArrayOfString;
  I: Integer;
begin
  Result := '';
  if not LoadStringsFromFile(LogFile, L) then
    Exit;
  for I := GetArrayLength(L) - 2 downto 0 do
    if Pos('suppressed message box', L[I]) > 0 then
    begin
      Result := #13#10#13#10 + ExtractFileName(Trim(L[I + 1]));
      Exit;
    end;
end;

{ التثبيت قبل صفحة «جارٍ التثبيت»: نصٌّ غير فارغ يوقف ويُعرض للعميل }
function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Code: Integer;
  Quiet, LogFile: String;
begin
  Result := '';
  LogFile := ExpandConstant('{tmp}\full.log');
  WriteStampSettings;
  Quiet := '/SILENT';
  if WizardSilent then
    Quiet := '/VERYSILENT';
  if MayClose then
    Quiet := Quiet + ' /CLOSEAPP=1';
  if not Exec(ExpandConstant('{tmp}\') + SetupFile,
      Quiet + ' /SUPPRESSMSGBOXES /NORESTART /SP- /LOG="' + LogFile + '"', '', SW_SHOW,
      ewWaitUntilTerminated, Code) then
    Result := 'تعذّر تشغيل ملف التثبيت: ' + SysErrorMessage(Code)
  else if Code <> 0 then
    Result := 'لم يكتمل التثبيت (' + IntToStr(Code) + '). بياناتك كما هي لم تتغيّر.' +
      '' + #13#10#13#10 + 'أعد تشغيل الجهاز، ثم افتح هذا الملف قبل أن تفتح البرنامج.' +
      Reason(LogFile);
  Log('online: setup exit ' + IntToStr(Code));
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  Code: Integer;
  Dir: String;
begin
  if (CurStep = ssDone) and not WizardSilent then
  begin
    Dir := DefDir('');
    Exec(Dir + '\{#AppExe}', '', Dir, SW_SHOWNORMAL, ewNoWait, Code);
  end;
end;
