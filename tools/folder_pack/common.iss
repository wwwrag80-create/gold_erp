{ المشترك بين ملف التثبيت الكامل (setup.iss) والصغير (online.iss) — داخل [Code] }
const
  StampMagic = 'GOLDERPSTAMPv001';
  StampTail = 24;
  MaxPayload = 4096;
  OpenReadShared = $0040;   { fmOpenRead or fmShareDenyNone }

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

{ يكتب إعدادات الاتصال المختومة في هذا الملف — ولا يغلب إعداداً موجوداً }
procedure WriteStampSettings;
var
  P: AnsiString;
  Dir, EnvFile, SrcFile, U: String;
begin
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
end;

{ ══ 5.12.105: البرنامج مفتوحٌ وقت التثبيت ══
  ومعه رابط المدير لا يخرج عند طلب الإغلاق بل يبقى بجوار الساعة، فتبقى ملفاته
  مشغولة ويتوقف النسخ في منتصفه (رمز 5). فيُعرف هنا بعملياته العاملة من مجلده
  ويُغلق بموافقة العميل قبل أن يُلمس أي ملف. }

{ عمليات تعمل من هذا المجلد (البرنامج ومتصفحه الداخلي). False: تعذّر السؤال }
function RunningIn(const Dir: String; var Pids: TArrayOfString): Boolean;
var
  Loc, Svc, Q, It: Variant;
  I, N: Integer;
  Base, P: String;
begin
  Result := False;
  SetArrayLength(Pids, 0);
  Base := Lowercase(AddBackslash(Dir));
  try
    Loc := CreateOleObject('WbemScripting.SWbemLocator');
    Svc := Loc.ConnectServer('.', 'root\CIMV2');
    Q := Svc.ExecQuery('SELECT ProcessId, ExecutablePath FROM Win32_Process');
    N := 0;
    for I := 0 to Q.Count - 1 do
    begin
      It := Q.ItemIndex(I);
      if not VarIsNull(It.ExecutablePath) then
      begin
        P := It.ExecutablePath;
        if Pos(Base, Lowercase(P)) = 1 then
        begin
          SetArrayLength(Pids, N + 1);
          Pids[N] := IntToStr(It.ProcessId);
          N := N + 1;
        end;
      end;
    end;
    Result := True;
  except
    Log('running: ' + GetExceptionMessage);
  end;
end;

function Locked(const FileName: String): Boolean;
var
  F: TFileStream;
begin
  Result := False;
  if not FileExists(FileName) then
    Exit;
  try
    F := TFileStream.Create(FileName, $0012);   { fmOpenReadWrite or fmShareExclusive }
    F.Free;
  except
    Result := True;
  end;
end;

function ProgramOpen(const Dir: String): Boolean;
var
  Pids: TArrayOfString;
begin
  if not DirExists(Dir) then
    Result := False
  else if RunningIn(Dir, Pids) then
    Result := GetArrayLength(Pids) > 0
  else
    Result := Locked(Dir + '\{#AppExe}');
end;

{ انتظارٌ لا يجمّد نافذة التثبيت }
procedure Pause;
var
  Code: Integer;
begin
  if not Exec(ExpandConstant('{sys}\ping.exe'), '-n 2 127.0.0.1', '', SW_HIDE,
      ewWaitUntilTerminated, Code) then
    Sleep(1000);
end;

{ يُطلب منه الإغلاق كزرّ ✕ (فيحفظ ما كُتب)، ثم يُنهى إن بقي بجوار الساعة }
function CloseProgram(const Dir: String): Boolean;
var
  Pids: TArrayOfString;
  Pass, I, Code: Integer;
  Force: String;
begin
  Result := False;
  for Pass := 0 to 2 do
  begin
    Force := '/F /T ';
    if Pass = 0 then
      Force := '';
    if RunningIn(Dir, Pids) then
    begin
      for I := 0 to GetArrayLength(Pids) - 1 do
        Exec(ExpandConstant('{sys}\taskkill.exe'), Force + '/PID ' + Pids[I], '',
          SW_HIDE, ewWaitUntilTerminated, Code);
    end
    else
      Exec(ExpandConstant('{sys}\taskkill.exe'), Force + '/IM {#AppExe}', '',
        SW_HIDE, ewWaitUntilTerminated, Code);
    for I := 1 to 10 do
    begin
      if not ProgramOpen(Dir) then
      begin
        Log('program closed (pass ' + IntToStr(Pass) + ')');
        Result := True;
        Exit;
      end;
      Pause;
    end;
  end;
  Log('program still open');
end;

{ بأزرارٍ عربية ولو كان ويندوز بالإنجليزية }
function AskClose: Boolean;
begin
  Result := TaskDialogMsgBox('البرنامج مفتوحٌ الآن على هذا الجهاز',
    'وقد يكون مخفياً بجوار الساعة. احفظ ما تعمل عليه، ثم أغلقه ليكتمل التثبيت.' +
    '' + #13#10#13#10 + 'بياناتك تبقى كما هي.',
    mbConfirmation, MB_OKCANCEL, ['أغلقه وثبّت', 'إلغاء'], 0) = IDOK;
end;
