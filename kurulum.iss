; FMU | Kare - Inno Setup kurulum betigi
#define AppName "FMU | Kare"
; Dosya ve kisayol adlarinda "|" kullanilamaz
#define AppFileName "FMU Kare"
#define AppExe "Kare.exe"
#ifndef AppVersion
  #define AppVersion "1.1.0"
#endif
#define AppPublisher "FMU"

[Setup]
AppId={{CDA932F6-87A6-4AC4-ADEA-9215CF55A571}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher={#AppPublisher}
AppCopyright=(c) 2026 {#AppPublisher}
DefaultDirName={autopf}\FMU Kare
DefaultGroupName={#AppFileName}
UsePreviousGroup=no
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
LicenseFile=dist\lisanslar\LISANS-VE-BILDIRIMLER.txt
OutputDir=kurulum_cikti
OutputBaseFilename=FMU-Kare-Kurulum-{#AppVersion}
SetupIconFile=simge.ico
UninstallDisplayIcon={app}\{#AppExe}
WizardStyle=modern
Compression=lzma2
SolidCompression=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
CloseApplications=yes

[Languages]
Name: "turkish"; MessagesFile: "compiler:Languages\Turkish.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "dist\Kare\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "dist\lisanslar\*"; DestDir: "{app}\lisanslar"; Flags: ignoreversion recursesubdirs createallsubdirs

[InstallDelete]
; Onceki ad (Ekran Yakala) ile kurulmus surumun dosya ve kisayollari
Type: files; Name: "{app}\EkranYakala.exe"
Type: filesandordirs; Name: "{autoprograms}\Ekran Yakala"
Type: files; Name: "{autodesktop}\Ekran Yakala.lnk"

[Icons]
Name: "{group}\{#AppFileName}"; Filename: "{app}\{#AppExe}"
Name: "{group}\Lisanslar"; Filename: "{app}\lisanslar"
Name: "{autodesktop}\{#AppFileName}"; Filename: "{app}\{#AppExe}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#AppExe}"; Description: "{cm:LaunchProgram,{#AppName}}"; Flags: nowait postinstall skipifsilent
