; Windows installer of the packaged executable (Inno Setup 6), built by build-aquarium.yml:
;   iscc /DVersion=2026.12.30 packaging\windows.iss
; Per user, so it needs no administrator. Tanks live in {localappdata}\Aquarium and are never removed.

[Setup]
AppId={{14E0C7D9-7E55-463B-B48D-574859F07A5D}
AppName=Aquarium
AppVersion={#Version}
AppVerName=Aquarium {#Version}
AppMutex=AquariumPaludarium
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
DefaultDirName={autopf}\Aquarium
DisableProgramGroupPage=yes
WizardStyle=modern
SetupIconFile=..\build\aquarium.ico
UninstallDisplayIcon={app}\Aquarium.exe
; The executable is already compressed.
Compression=none
OutputDir=..\dist
OutputBaseFilename=Aquarium-Setup
ShowLanguageDialog=no

[Languages]
Name: "en"; MessagesFile: "compiler:Default.isl"
Name: "pt"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "..\dist\Aquarium.exe"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\Aquarium"; Filename: "{app}\Aquarium.exe"
Name: "{autodesktop}\Aquarium"; Filename: "{app}\Aquarium.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\Aquarium.exe"; Description: "{cm:LaunchProgram,Aquarium}"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
Type: filesandordirs; Name: "{localappdata}\Aquarium\cache"
