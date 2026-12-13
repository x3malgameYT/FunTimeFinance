; Compile with scripts/build_installer.py. This file intentionally uses only
; ASCII; built-in English/Russian messages provide the localized wizard.
#ifndef AppVersion
  #error AppVersion is required
#endif
#ifndef BundleDir
  #error BundleDir is required
#endif
#ifndef OutputDir
  #error OutputDir is required
#endif
#define AppName "FunTime Finance"

[Setup]
AppId={{6E5820B1-560E-44E5-AF42-F6567D4334F0}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher=x3malgameYT
AppPublisherURL=https://github.com/x3malgameYT/FunTimeFinance
AppSupportURL=https://github.com/x3malgameYT/FunTimeFinance/issues
AppUpdatesURL=https://github.com/x3malgameYT/FunTimeFinance/releases/latest
DefaultDirName={localappdata}\Programs\FunTime Finance
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
DisableWelcomePage=no
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
WizardStyle=modern
SetupIconFile=..\funtime_finance\assets\logo.ico
UninstallDisplayIcon={app}\versions\{#AppVersion}\FunTimeFinance.exe
UninstallDisplayName={#AppName}
OutputDir={#OutputDir}
OutputBaseFilename=FunTimeFinance-{#AppVersion}-windows-x64-setup
VersionInfoVersion={#AppVersion}
Compression=lzma2/normal
SolidCompression=yes
CloseApplications=no
RestartApplications=no
UsePreviousAppDir=yes

[Languages]
Name: "russian"; MessagesFile: "compiler:Languages\Russian.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
Source: "{#BundleDir}\*"; DestDir: "{app}\versions\{#AppVersion}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\versions\{#AppVersion}\FunTimeFinance.exe"; WorkingDir: "{app}\versions\{#AppVersion}"
Name: "{group}\{cm:UninstallProgram,{#AppName}}"; Filename: "{uninstallexe}"
Name: "{userdesktop}\{#AppName}"; Filename: "{app}\versions\{#AppVersion}\FunTimeFinance.exe"; WorkingDir: "{app}\versions\{#AppVersion}"; Tasks: desktopicon

[Run]
Filename: "{app}\versions\{#AppVersion}\FunTimeFinance.exe"; Description: "{cm:LaunchProgram,{#AppName}}"; Flags: nowait postinstall skipifsilent unchecked

[Code]
procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  RunValue, OwnedPrefix, UpdatePrefix: String;
begin
  if CurUninstallStep = usPostUninstall then
  begin
    // Remove only this installed copy's startup entry. Portable/update copies
    // and the entire user data directory are left untouched.
    OwnedPrefix := Lowercase('"' + ExpandConstant('{app}') + '\versions\');
    UpdatePrefix := Lowercase('"' + ExpandConstant('{localappdata}') + '\FunTimeFinance\app-versions\');
    if RegQueryStringValue(HKCU,
       'Software\Microsoft\Windows\CurrentVersion\Run',
       'FunTimeFinance', RunValue) then
    begin
      if (Pos(OwnedPrefix, Lowercase(RunValue)) = 1) or
         (Pos(UpdatePrefix, Lowercase(RunValue)) = 1) then
        RegDeleteValue(HKCU,
          'Software\Microsoft\Windows\CurrentVersion\Run', 'FunTimeFinance');
    end;
  end;
end;
