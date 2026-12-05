; Inno Setup script for Cosmos MIDI Kontrol (built by .github/workflows/release.yml).
;   iscc /DAppVersion=1.0.0 packaging\installer.iss
; Expects the PyInstaller folder build in dist\CosmosMidiKontrol\.
;
; Installs per user into %LOCALAPPDATA%\Programs, so it needs no administrator rights
; and cmk.ini next to the program stays editable. Everything is in the installer:
; nothing is downloaded, so it works on an offline PC.

#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif
#define AppName "Cosmos MIDI Kontrol"
#define AppExe "CosmosMidiKontrol.exe"

[Setup]
AppId={{6F0C2A5E-3B1D-4C8E-9A57-C05A1D1C0B2E}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher=Merlinlcb
AppPublisherURL=https://github.com/merlinlcb/CosmosMidiKontrol
DefaultDirName={autopf}\CosmosMidiKontrol
DefaultGroupName={#AppName}
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
OutputDir=..\dist
OutputBaseFilename=CosmosMidiKontrol-Setup
SetupIconFile=..\build\icon.ico
UninstallDisplayIcon={app}\{#AppExe}
LicenseFile=..\LICENSE
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "..\dist\CosmosMidiKontrol\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion
; Keep the user's settings on upgrade.
Source: "cmk.ini"; DestDir: "{app}"; Flags: onlyifdoesntexist uninsneveruninstall
Source: "..\README.md"; DestDir: "{app}"; DestName: "README.txt"
Source: "..\LICENSE"; DestDir: "{app}"; DestName: "LICENSE.txt"

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\{#AppExe}"; WorkingDir: "{app}"
Name: "{group}\Settings (cmk.ini)"; Filename: "notepad.exe"; Parameters: """{app}\cmk.ini"""
Name: "{group}\List MIDI devices"; Filename: "{app}\{#AppExe}"; Parameters: "--list"; WorkingDir: "{app}"
Name: "{group}\Read me"; Filename: "{app}\README.txt"
Name: "{group}\Uninstall {#AppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; WorkingDir: "{app}"; Tasks: desktopicon

[Run]
Filename: "notepad.exe"; Parameters: """{app}\cmk.ini"""; Description: "Review the settings (cmk.ini)"; Flags: postinstall nowait skipifsilent unchecked
Filename: "{app}\{#AppExe}"; Description: "Start {#AppName}"; Flags: postinstall nowait skipifsilent unchecked
