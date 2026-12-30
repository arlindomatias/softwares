; Windows installer of release\paper-atlas.exe (Inno Setup 6), built by build-paper-atlas.yml:
;   iscc /DVersion=0.2.0 packaging\windows.iss
; Per user, so it needs no administrator. The library is never removed.

[Setup]
AppId={{F44B7BEA-3267-4381-BAA0-2D7DC545B456}
AppName=Paper Atlas
AppVersion={#Version}
AppVerName=Paper Atlas {#Version}
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
DefaultDirName={autopf}\Paper Atlas
DisableProgramGroupPage=yes
WizardStyle=modern
SetupIconFile=paper-atlas.ico
UninstallDisplayIcon={app}\paper-atlas.ico
OutputDir=..\release
OutputBaseFilename=paper-atlas-windows-setup
ShowLanguageDialog=no

[Languages]
Name: "en"; MessagesFile: "compiler:Default.isl"
Name: "pt"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "..\release\paper-atlas.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "paper-atlas.ico"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\Paper Atlas"; Filename: "{app}\paper-atlas.exe"; IconFilename: "{app}\paper-atlas.ico"
Name: "{autodesktop}\Paper Atlas"; Filename: "{app}\paper-atlas.exe"; IconFilename: "{app}\paper-atlas.ico"; Tasks: desktopicon

[Run]
Filename: "{app}\paper-atlas.exe"; Description: "{cm:LaunchProgram,Paper Atlas}"; Flags: nowait postinstall skipifsilent

[Code]
function Ask(Method, Path: String): String;
var
  Request: Variant;
begin
  Result := '';
  try
    Request := CreateOleObject('WinHttp.WinHttpRequest.5.1');
    Request.SetTimeouts(2000, 2000, 2000, 2000);
    Request.Open(Method, 'http://127.0.0.1:4317/api/' + Path, False);
    Request.Send('');
    Result := Request.ResponseText;
  except
  end;
end;

{ The program has no window, so it may still run after its browser tab is closed.
  It ends by itself after the requests in progress. }
procedure Quit;
var
  I: Integer;
begin
  if Pos('"paper-atlas"', Ask('GET', 'app')) = 0 then Exit;
  Ask('POST', 'quit');
  for I := 1 to 20 do
  begin
    Sleep(500);
    if Ask('GET', 'app') = '' then Break;
  end;
  Sleep(1000);
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  Quit;
  Result := '';
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if CurUninstallStep = usUninstall then Quit;
end;
