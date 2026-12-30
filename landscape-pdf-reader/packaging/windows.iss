; Windows installer of the files in dist (Inno Setup 6), built by landscape-pdf-reader-windows.yml:
;   iscc /DVersion=0.1.3 packaging\windows.iss
; Per user, so it needs no administrator. Notes and settings are never removed.

#define Exe "Landscape PDF Reader.exe"

[Setup]
AppId={{01FBBCA0-12E0-4F85-BEA5-C1E34C45145C}
AppName=Landscape PDF Reader
AppVersion={#Version}
AppVerName=Landscape PDF Reader {#Version}
AppMutex=LandscapePdfReader
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
DefaultDirName={autopf}\Landscape PDF Reader
DisableProgramGroupPage=yes
ChangesAssociations=yes
WizardStyle=modern
SetupIconFile=..\crates\reader-desktop\icon.ico
UninstallDisplayIcon={app}\{#Exe}
OutputDir=..\setup
OutputBaseFilename=landscape-pdf-reader-{#Version}-windows-x64-setup
ShowLanguageDialog=no

[Languages]
Name: "en"; MessagesFile: "compiler:Default.isl"
Name: "pt"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "..\dist\landscape-pdf-reader\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs

[Icons]
Name: "{autoprograms}\Landscape PDF Reader"; Filename: "{app}\{#Exe}"
Name: "{autodesktop}\Landscape PDF Reader"; Filename: "{app}\{#Exe}"; Tasks: desktopicon

; Adds the reader to Open With. The default PDF program stays the same.
[Registry]
Root: HKA; Subkey: "Software\Classes\LandscapePdfReader.pdf"; ValueType: string; ValueData: "PDF"; Flags: uninsdeletekey
Root: HKA; Subkey: "Software\Classes\LandscapePdfReader.pdf\Application"; ValueType: string; ValueName: "ApplicationName"; ValueData: "Landscape PDF Reader"
Root: HKA; Subkey: "Software\Classes\LandscapePdfReader.pdf\DefaultIcon"; ValueType: string; ValueData: "{app}\{#Exe},0"
Root: HKA; Subkey: "Software\Classes\LandscapePdfReader.pdf\shell\open\command"; ValueType: string; ValueData: """{app}\{#Exe}"" ""%1"""
Root: HKA; Subkey: "Software\Classes\.pdf\OpenWithProgids"; ValueType: string; ValueName: "LandscapePdfReader.pdf"; ValueData: ""; Flags: uninsdeletevalue

[Run]
Filename: "{app}\{#Exe}"; Description: "{cm:LaunchProgram,Landscape PDF Reader}"; Flags: nowait postinstall skipifsilent
