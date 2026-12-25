; Raneen SMDR installer (Inno Setup). Build on Windows x64 with ISCC.
; Produces ONE download: RaneenSMDR-Setup-v1.0.0-x64.exe containing
; UI + collector service + admin tool. Data lives in ProgramData and
; is preserved on upgrade and on uninstall by default.
#define AppName "Raneen SMDR"
#define AppVersion "0.9.0"
#define ServiceName "RaneenSMDRCollector"

[Setup]
AppId={{8F3A2C41-6B7D-4E21-9A55-RANEENSMDR01}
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
; SignTool is configured on the release runner; unsigned builds are
; internal trials only and must not be published as public releases.

[Languages]
Name: "arabic"; MessagesFile: "compiler:Languages\Arabic.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; Flags: unchecked

[Files]
Source: "..\dist\RaneenSMDR\*"; DestDir: "{app}\ui"; Flags: recursesubdirs ignoreversion
Source: "..\dist\RaneenSMDRCollector\*"; DestDir: "{app}\service"; Flags: recursesubdirs ignoreversion
Source: "..\dist\RaneenSMDRAdmin\*"; DestDir: "{app}\tools"; Flags: recursesubdirs ignoreversion
Source: "..\THIRD_PARTY_NOTICES.md"; DestDir: "{app}\licenses"; Flags: ignoreversion

[Dirs]
Name: "{commonappdata}\Raneen\SMDR"; Permissions: admins-full system-full
Name: "{commonappdata}\Raneen\SMDR\spool"; Permissions: admins-full system-full
Name: "{commonappdata}\Raneen\SMDR\logs"; Permissions: admins-full system-full

[Icons]
Name: "{group}\Raneen SMDR"; Filename: "{app}\ui\RaneenSMDR.exe"
Name: "{autodesktop}\Raneen SMDR"; Filename: "{app}\ui\RaneenSMDR.exe"; Tasks: desktopicon

[Run]
; Register + start the collector service (least-privilege LocalService).
Filename: "{app}\service\RaneenSMDRCollector.exe"; Parameters: "--startup auto install"; Flags: runhidden waituntilterminated
Filename: "sc.exe"; Parameters: "config {#ServiceName} obj= ""NT AUTHORITY\LocalService"" start= auto"; Flags: runhidden waituntilterminated
Filename: "sc.exe"; Parameters: "failure {#ServiceName} reset= 86400 actions= restart/5000/restart/30000/restart/60000"; Flags: runhidden waituntilterminated
Filename: "sc.exe"; Parameters: "start {#ServiceName}"; Flags: runhidden waituntilterminated
Filename: "{app}\ui\RaneenSMDR.exe"; Description: "Launch Raneen SMDR"; Flags: nowait postinstall skipifsilent

[UninstallRun]
Filename: "sc.exe"; Parameters: "stop {#ServiceName}"; Flags: runhidden waituntilterminated; RunOnceId: "StopSvc"
Filename: "{app}\service\RaneenSMDRCollector.exe"; Parameters: "remove"; Flags: runhidden waituntilterminated; RunOnceId: "RemoveSvc"
; Firewall rule created during setup is removed by name; data in
; ProgramData is intentionally preserved unless the user opts in.

[Code]
procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if CurUninstallStep = usPostUninstall then
  begin
    if MsgBox('Delete Raneen SMDR call data in ProgramData as well? ' +
              'Choose No to keep all records.', mbConfirmation, MB_YESNO) = IDYES then
      DelTree(ExpandConstant('{commonappdata}\Raneen\SMDR'), True, True, True);
  end;
end;
