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
