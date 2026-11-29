; Inno Setup script for the Richard Windows installer.
; Built by GitHub Actions:  iscc /DMyAppVersion=1.2.3 installer\richard.iss
; Per-user install (no admin prompt), so in-app updates can install silently.

#ifndef MyAppVersion
  #define MyAppVersion "0.0.0"
#endif

[Setup]
AppId={{8C1B6E4A-7D2F-4E1B-9A5C-3F0D2B7E9A11}
AppName=Richard
AppVersion={#MyAppVersion}
AppVerName=Richard {#MyAppVersion}
AppPublisher=KappinChromie
AppPublisherURL=https://github.com/KappinChromie/Richard-computer-assistant
AppSupportURL=https://github.com/KappinChromie/Richard-computer-assistant/issues
AppUpdatesURL=https://github.com/KappinChromie/Richard-computer-assistant/releases
DefaultDirName={localappdata}\Programs\Richard
DefaultGroupName=Richard
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=..\dist
OutputBaseFilename=Richard-{#MyAppVersion}-Setup
SetupIconFile=..\assets\richard.ico
UninstallDisplayIcon={app}\Richard.exe
UninstallDisplayName=Richard
LicenseFile=..\LICENSE
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes
RestartApplications=no

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"
Name: "startup"; Description: "Start Richard when I log in"

[Files]
Source: "..\dist\Richard\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[InstallDelete]
; clean out the previous version's program files (your settings and memory live elsewhere)
Type: filesandordirs; Name: "{app}\_internal"

[Icons]
Name: "{autoprograms}\Richard"; Filename: "{app}\Richard.exe"; AppUserModelID: "Richard.VoiceAssistant"
Name: "{autodesktop}\Richard"; Filename: "{app}\Richard.exe"; Tasks: desktopicon; AppUserModelID: "Richard.VoiceAssistant"
Name: "{userstartup}\Richard"; Filename: "{app}\Richard.exe"; Parameters: "--minimized"; Tasks: startup; AppUserModelID: "Richard.VoiceAssistant"

[Run]
; normal install: offer to launch.  silent install (in-app update): always relaunch.
Filename: "{app}\Richard.exe"; Description: "Launch Richard now"; Flags: nowait postinstall skipifsilent
Filename: "{app}\Richard.exe"; Flags: nowait; Check: WizardSilent
