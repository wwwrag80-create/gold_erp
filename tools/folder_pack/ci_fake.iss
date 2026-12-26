; ملف تثبيتٍ صغير يقوم مقام الكامل عند فحص online.iss وحده (دقيقتان بدل ساعة)
#define AppExe "gold_erp.exe"
[Setup]
AppId=Gold_ERP_CI_Fake
AppName=ci-fake
AppVersion={#MyVersion}
DefaultDirName={code:DefDir}
PrivilegesRequired=lowest
OutputDir={#OutDir}
OutputBaseFilename=Gold_ERP_Setup_{#MyVersion}
[Files]
Source: "{sys}\cmd.exe"; DestDir: "{app}"; DestName: "{#AppExe}"; Flags: external ignoreversion
[Code]
#include "common.iss"
