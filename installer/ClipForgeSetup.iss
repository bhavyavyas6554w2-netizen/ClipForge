; ClipForge Windows Installer Script (Inno Setup 6)
; Build via: installer\build_installer.bat

#define MyAppName "ClipForge"
#ifndef MyAppVersion
  #define MyAppVersion "1.0.0"
#endif
#define MyAppPublisher "ClipForge"
#define MyAppURL "https://github.com/bhavyavyas6554w2-netizen/ClipForge"
#define MyAppLauncher "ClipForge.bat"

[Setup]
AppId={{8F4C2D6E-3B1A-4E9C-9A7D-2F5B8C1E4A30}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
AppSupportURL={#MyAppURL}
AppUpdatesURL={#MyAppURL}
DefaultDirName={localappdata}\Programs\{#MyAppName}
DefaultGroupName={#MyAppName}
AllowNoIcons=yes
LicenseFile=..\LICENSE
OutputDir=..\dist
OutputBaseFilename=ClipForge-Setup
Compression=lzma2/normal
SolidCompression=yes
WizardStyle=modern
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
UninstallDisplayName={#MyAppName}
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
ChangesEnvironment=no

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"
Name: "runsetup"; Description: "Set up Python .venv, Web Studio dependencies, and run System Doctor (recommended)"; Flags: checkedonce

[Files]
; Root launchers and project metadata (never bundle .env, tokens, credentials, or temp media)
Source: "..\ClipForge.bat"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\install.bat"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\install.sh"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\start_clipforge.sh"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\config.json"; DestDir: "{app}"; Flags: onlyifdoesntexist uninsneveruninstall
Source: "..\.env.example"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\pyproject.toml"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\requirements.txt"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\README.md"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\LICENSE"; DestDir: "{app}"; Flags: ignoreversion

; Python package, helper scripts, docs, and Web Studio source
Source: "..\clipforge\*"; DestDir: "{app}\clipforge"; Excludes: "__pycache__,*.pyc,*.pyo"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\scripts\*"; DestDir: "{app}\scripts"; Excludes: "__pycache__,*.pyc,*.pyo"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\docs\*"; DestDir: "{app}\docs"; Flags: ignoreversion recursesubdirs createallsubdirs skipifsourcedoesntexist
Source: "..\web\*"; DestDir: "{app}\web"; Excludes: "node_modules,dist,.env,.env.*"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\assets\*"; DestDir: "{app}\assets"; Excludes: "*.ttf,*.otf,*.tflite,*.mp3,*.wav"; Flags: ignoreversion recursesubdirs createallsubdirs skipifsourcedoesntexist

[Icons]
Name: "{autoprograms}\{#MyAppName}\{#MyAppName} Studio"; Filename: "{app}\{#MyAppLauncher}"; Parameters: "--studio"; WorkingDir: "{app}"; Comment: "Launch ClipForge Web Studio and Local API"
Name: "{autoprograms}\{#MyAppName}\{#MyAppName} Launcher"; Filename: "{app}\{#MyAppLauncher}"; WorkingDir: "{app}"; Comment: "Open ClipForge interactive menu"
Name: "{autoprograms}\{#MyAppName}\{#MyAppName} System Doctor"; Filename: "{app}\{#MyAppLauncher}"; Parameters: "--doctor"; WorkingDir: "{app}"; Comment: "Check ClipForge environment health"
Name: "{autoprograms}\{#MyAppName}\Uninstall {#MyAppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppLauncher}"; Parameters: "--studio"; WorkingDir: "{app}"; Tasks: desktopicon; Comment: "Launch ClipForge Web Studio and Local API"

[Run]
Filename: "{app}\install.bat"; Parameters: "--yes"; WorkingDir: "{app}"; StatusMsg: "Installing Python .venv and Web Studio dependencies..."; Tasks: runsetup; Flags: postinstall waituntilterminated
Filename: "{app}\{#MyAppLauncher}"; Parameters: "--studio"; Description: "Launch ClipForge Web Studio now"; WorkingDir: "{app}"; Flags: postinstall nowait skipifsilent unchecked

[UninstallDelete]
; Always clean generated runtime environments and caches; preserve .env, config.json, and user credentials by default
Type: filesandordirs; Name: "{app}\.venv"
Type: filesandordirs; Name: "{app}\web\node_modules"
Type: filesandordirs; Name: "{app}\web\dist"
Type: filesandordirs; Name: "{app}\clipforge.egg-info"
Type: filesandordirs; Name: "{app}\temp\logs"

[Code]
procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  EnvFile: string;
  ConfigFile: string;
  TempDir: string;
  CredsFile: string;
  TokenFile: string;
  YtTokenFile: string;
  CookiesFile: string;
  PromptText: string;
begin
  if CurUninstallStep = usPostUninstall then
  begin
    EnvFile := ExpandConstant('{app}\.env');
    ConfigFile := ExpandConstant('{app}\config.json');
    TempDir := ExpandConstant('{app}\temp');
    CredsFile := ExpandConstant('{app}\credentials.json');
    TokenFile := ExpandConstant('{app}\token.json');
    YtTokenFile := ExpandConstant('{app}\youtube_token.json');
    CookiesFile := ExpandConstant('{app}\cookies.txt');

    if FileExists(EnvFile) or FileExists(ConfigFile) or DirExists(TempDir) or FileExists(CredsFile) or FileExists(TokenFile) then
    begin
      if not UninstallSilent() then
      begin
        PromptText :=
          'ClipForge program files and virtual environments have been removed.' + #13#10 + #13#10 +
          'Your personal settings and local data (.env, config.json, OAuth tokens, and temp\ clips) were preserved in:' + #13#10 +
          ExpandConstant('{app}') + #13#10 + #13#10 +
          'Do you want to PERMANENTLY DELETE your .env, config.json, tokens, and temp\ data as well?';
        if MsgBox(PromptText, mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES then
        begin
          DeleteFile(EnvFile);
          DeleteFile(ConfigFile);
          DeleteFile(CredsFile);
          DeleteFile(TokenFile);
          DeleteFile(YtTokenFile);
          DeleteFile(CookiesFile);
          DelTree(TempDir, True, True, True);
          RemoveDir(ExpandConstant('{app}'));
        end;
      end;
    end;
  end;
end;
