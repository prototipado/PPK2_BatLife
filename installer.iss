; BattLab-PPK2 Inno Setup script (optional)
; Requires Inno Setup 6.x. This is a SEPARATE optional step (not run by build.bat).

#define MyAppName "BattLab PPK2"
#define MyAppVersion "1.0.0"
#define MyAppPublisher "BattLab PPK2 (based on BattLab-One by Bluebird Labs, MIT)"
#define MyAppExeName "BattLab-PPK2.exe"

[Setup]
AppId={{C8D5E2D6-6F6B-4F2B-9F4D-5B7A9D1A2C33}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={autopf}\BattLab-PPK2
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
; Output installer
OutputDir=dist
OutputBaseFilename=BattLab-PPK2-v{#MyAppVersion}-setup
Compression=lzma
SolidCompression=yes
WizardStyle=modern
ArchitecturesInstallIn64BitMode=x64

[Languages]
Name: "spanish"; MessagesFile: "compiler:Languages\Spanish.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
; Build first with build.bat so dist\BattLab-PPK2\ exists
Source: "dist\BattLab-PPK2\{#MyAppExeName}"; DestDir: "{app}"; Flags: ignoreversion
Source: "dist\BattLab-PPK2\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{group}\{cm:UninstallProgram,{#MyAppName}}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#StringChange(MyAppName, '&', '&&')}}"; Flags: nowait postinstall skipifsilent
