; Raneen SMDR installer (Inno Setup 6). Build on Windows x64 with ISCC.
; Produces ONE download: RaneenSMDR-Setup-v<AppVersion>-x64.exe containing
; AppVersion is passed by CI from VERSION (single source):
;   ISCC /DAppVersion=<version> packaging\installer.iss
; UI + collector service + admin tool. Data lives in ProgramData and is
; preserved on upgrade and on uninstall by default (silent uninstall
; never deletes data). RC builds are unsigned pre-releases unless the
; release runner signs them; unsigned = internal/field trial only.
#define AppName "Raneen SMDR"
#ifndef AppVersion
#define AppVersion "0.0.0-dev"
#endif
#define ServiceName "RaneenSMDRCollector"
#define UsersGroup "RaneenSMDRUsers"

[Setup]
AppId={{8F3A2C41-6B7D-4E21-9A55-3C7E1B90D214}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher=Raneen
DefaultDirName={autopf}\Raneen\SMDR
DefaultGroupName=Raneen SMDR
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
PrivilegesRequired=admin
OutputDir=..\dist-release
OutputBaseFilename=RaneenSMDR-Setup-v{#AppVersion}-x64
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
LicenseFile=..\LICENSE.txt
SetupIconFile=raneen.ico
UninstallDisplayIcon={app}\ui\RaneenSMDR.exe
; SignTool is configured on the release runner; checksum is generated
; AFTER signing. Unsigned builds must not be published as stable.

[Languages]
Name: "arabic"; MessagesFile: "compiler:Languages\Arabic.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; Flags: unchecked

[Files]
Source: "..\dist\RaneenSMDR\*"; DestDir: "{app}\ui"; Flags: recursesubdirs ignoreversion
Source: "..\dist\RaneenSMDRCollector\*"; DestDir: "{app}\service"; Flags: recursesubdirs ignoreversion
Source: "..\dist\RaneenSMDRAdmin\*"; DestDir: "{app}\tools"; Flags: recursesubdirs ignoreversion
Source: "..\LICENSE.txt"; DestDir: "{app}\licenses"; Flags: ignoreversion
Source: "..\THIRD_PARTY_NOTICES.md"; DestDir: "{app}\licenses"; Flags: ignoreversion
Source: "..\THIRD_PARTY_NOTICES.txt"; DestDir: "{app}\licenses"; Flags: ignoreversion skipifsourcedoesntexist
Source: "..\RELEASE_NOTES.md"; DestDir: "{app}\licenses"; Flags: ignoreversion skipifsourcedoesntexist
Source: "..\AVAYA_LIVE_UAT.md"; DestDir: "{app}\licenses"; Flags: ignoreversion skipifsourcedoesntexist
Source: "..\docs\avaya-setup-ar.md"; DestDir: "{app}\docs"; Flags: ignoreversion skipifsourcedoesntexist
Source: "..\docs\avaya-setup-en.md"; DestDir: "{app}\docs"; Flags: ignoreversion skipifsourcedoesntexist

[Dirs]
; DB/spool stay restricted to admins + SYSTEM + the service account
; (LocalService grant is applied in [Run] by SID). Only backups/ and
; staging/ are ACLed for the GUI group so backup/restore can work
; without giving the GUI access to the live database.
Name: "{commonappdata}\Raneen\SMDR"; Permissions: admins-full system-full
Name: "{commonappdata}\Raneen\SMDR\spool"; Permissions: admins-full system-full
Name: "{commonappdata}\Raneen\SMDR\logs"; Permissions: admins-full system-full
Name: "{commonappdata}\Raneen\SMDR\backups"; Permissions: admins-full system-full
Name: "{commonappdata}\Raneen\SMDR\staging"; Permissions: admins-full system-full

[Icons]
Name: "{group}\Raneen SMDR"; Filename: "{app}\ui\RaneenSMDR.exe"; IconFilename: "{app}\ui\RaneenSMDR.exe"
Name: "{autodesktop}\Raneen SMDR"; Filename: "{app}\ui\RaneenSMDR.exe"; IconFilename: "{app}\ui\RaneenSMDR.exe"; Tasks: desktopicon

[Run]
; 1) Local group for GUI/IPC access; add the installing user.
Filename: "net.exe"; Parameters: "localgroup {#UsersGroup} /add"; Flags: runhidden waituntilterminated
Filename: "net.exe"; Parameters: "localgroup {#UsersGroup} ""{username}"" /add"; Flags: runhidden waituntilterminated
; 2) Service account (LocalService, SID S-1-5-19) may modify data;
;    GUI group may read backups and write staging only.
Filename: "icacls.exe"; Parameters: """{commonappdata}\Raneen\SMDR"" /grant *S-1-5-19:(OI)(CI)M /T /Q"; Flags: runhidden waituntilterminated
Filename: "icacls.exe"; Parameters: """{commonappdata}\Raneen\SMDR\backups"" /grant ""{#UsersGroup}"":(OI)(CI)R /Q"; Flags: runhidden waituntilterminated
Filename: "icacls.exe"; Parameters: """{commonappdata}\Raneen\SMDR\staging"" /grant ""{#UsersGroup}"":(OI)(CI)M /Q"; Flags: runhidden waituntilterminated
; 3) Register the service only when absent (upgrade keeps registration);
;    least-privilege LocalService, auto start, recovery restarts.
Filename: "{app}\service\RaneenSMDRCollector.exe"; Parameters: "--startup auto install"; Flags: runhidden waituntilterminated; Check: ServiceMissing
Filename: "sc.exe"; Parameters: "config {#ServiceName} obj= ""NT AUTHORITY\LocalService"" start= auto"; Flags: runhidden waituntilterminated
Filename: "sc.exe"; Parameters: "failure {#ServiceName} reset= 86400 actions= restart/5000/restart/30000/restart/60000"; Flags: runhidden waituntilterminated
; 4) Inbound firewall rule scoped to the collector program on
;    private/domain profiles (source-IP allowlist is enforced in app).
Filename: "netsh.exe"; Parameters: "advfirewall firewall delete rule name=""Raneen SMDR Collector"""; Flags: runhidden waituntilterminated
Filename: "netsh.exe"; Parameters: "advfirewall firewall add rule name=""Raneen SMDR Collector"" dir=in action=allow program=""{app}\service\RaneenSMDRCollector.exe"" profile=private,domain enable=yes"; Flags: runhidden waituntilterminated
; 5) Start service, then offer the GUI (setup wizard on first run).
Filename: "sc.exe"; Parameters: "start {#ServiceName}"; Flags: runhidden waituntilterminated
Filename: "{app}\ui\RaneenSMDR.exe"; Description: "Launch Raneen SMDR"; Flags: nowait postinstall skipifsilent

[UninstallRun]
Filename: "sc.exe"; Parameters: "stop {#ServiceName}"; Flags: runhidden waituntilterminated; RunOnceId: "StopSvc"
Filename: "{app}\service\RaneenSMDRCollector.exe"; Parameters: "remove"; Flags: runhidden waituntilterminated; RunOnceId: "RemoveSvc"
Filename: "netsh.exe"; Parameters: "advfirewall firewall delete rule name=""Raneen SMDR Collector"""; Flags: runhidden waituntilterminated; RunOnceId: "RemoveFw"
; ProgramData records are preserved by default (see [Code]).

[Code]
function ServiceExists: Boolean;
var
  ResultCode: Integer;
begin
  Result := Exec('sc.exe', 'query {#ServiceName}', '', SW_HIDE,
                 ewWaitUntilTerminated, ResultCode) and (ResultCode = 0);
end;

function ServiceMissing: Boolean;
begin
  Result := not ServiceExists;
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  ResultCode: Integer;
begin
  { Upgrade: stop the running collector so its exe/DB are not locked.
    Data in ProgramData is untouched. }
  if ServiceExists then
    Exec('sc.exe', 'stop {#ServiceName}', '', SW_HIDE,
         ewWaitUntilTerminated, ResultCode);
  Result := '';
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  ResultCode: Integer;
  Attempt: Integer;
begin
  if CurStep = ssPostInstall then
  begin
    { The [Run] sc.exe start was previously fire-and-forget: a
      service that failed to register/start left the GUI showing
      "service unavailable" with no installer-side signal. Verify
      RUNNING, retry the start, and tell the user plainly. }
    for Attempt := 1 to 6 do
    begin
      if Exec('cmd.exe', '/c sc.exe query {#ServiceName} | findstr /C:"RUNNING"',
              '', SW_HIDE, ewWaitUntilTerminated, ResultCode)
         and (ResultCode = 0) then
        Exit;
      Exec('sc.exe', 'start {#ServiceName}', '', SW_HIDE,
           ewWaitUntilTerminated, ResultCode);
      Sleep(2000);
    end;
    if not WizardSilent then
      MsgBox('Raneen SMDR Collector service did not start. ' +
             'Open Windows Services, start RaneenSMDRCollector, ' +
             'then launch Raneen SMDR. If it still fails, ' +
             'reinstall as administrator.',
             mbError, MB_OK);
  end;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if CurUninstallStep = usPostUninstall then
  begin
    { Silent uninstall always preserves data; interactive asks. }
    if not UninstallSilent then
      if MsgBox('Delete Raneen SMDR call data in ProgramData as well? ' +
                'Choose No to keep all records.', mbConfirmation,
                MB_YESNO or MB_DEFBUTTON2) = IDYES then
        DelTree(ExpandConstant('{commonappdata}\Raneen\SMDR'),
                True, True, True);
  end;
end;
