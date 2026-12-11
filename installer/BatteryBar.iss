; Inno Setup 6 script: per-user install, no admin rights needed.
#define AppVersion "0.3.0"

[Setup]
AppId={{6E1F4C2A-7B3D-4E59-9A1C-BA77E2B0BA77}
AppName=BatteryBar
AppVersion={#AppVersion}
AppPublisher=BatteryBar
DefaultDirName={localappdata}\Programs\BatteryBar
DefaultGroupName=BatteryBar
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=..\dist
OutputBaseFilename=BatteryBar-Setup
SetupIconFile=..\assets\batterybar.ico
UninstallDisplayIcon={app}\BatteryBar.exe
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; Flags: unchecked
Name: "startup"; Description: "Start BatteryBar when Windows starts"; Flags: unchecked

[Files]
Source: "..\dist\BatteryBar\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{autoprograms}\BatteryBar"; Filename: "{app}\BatteryBar.exe"
Name: "{autodesktop}\BatteryBar"; Filename: "{app}\BatteryBar.exe"; Tasks: desktopicon

[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "BatteryBar"; \
  ValueData: """{app}\BatteryBar.exe"" --minimized"; Flags: uninsdeletevalue; Tasks: startup

[Run]
Filename: "{app}\BatteryBar.exe"; Description: "Open BatteryBar"; Flags: nowait postinstall skipifsilent

[UninstallRun]
Filename: "{cmd}"; Parameters: "/C taskkill /IM BatteryBar.exe /F"; Flags: runhidden; RunOnceId: "StopBatteryBar"
