; Inno Setup 6 Script for Studio AI - Karimov Production
#ifndef MyAppVersion
  #define MyAppVersion "1.0.0"
#endif
#ifndef MyChannel
  #define MyChannel "stable"
#endif

[Setup]
AppId={{7E8E6E74-9A4B-4E9C-A7F1-3A91C8D20F10}
AppName=Studio AI
AppVersion={#MyAppVersion}
AppVerName=Studio AI {#MyAppVersion}
AppPublisher=Karimov Production
AppSupportURL=mailto:karimov.video.edit@gmail.com
DefaultDirName={autopf}\KarimovProduction\StudioAI
DefaultGroupName=Studio AI
OutputDir=dist_installer
OutputBaseFilename=StudioAI-Setup-{#MyAppVersion}-{#MyChannel}-win64
Compression=lzma2/ultra64
SolidCompression=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
PrivilegesRequired=admin
DisableProgramGroupPage=yes
UninstallDisplayName=Studio AI {#MyAppVersion}
UninstallDisplayIcon={app}\StudioAI.exe

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"
Name: "russian"; MessagesFile: "compiler:Languages\Russian.isl"

[Tasks]
Name: "desktopicon"; Description: "Ish stoliga yorliq yaratish (Desktop icon)"; GroupDescription: "Qo'shimcha:"

[Files]
Source: "..\dist\StudioAI\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\premiere-extension\*"; DestDir: "{commonappdata}\Adobe\CEP\extensions\com.karimovproduction.aieditor.bridge"; Flags: ignoreversion recursesubdirs createallsubdirs

[Registry]
; Enable Adobe Premiere Pro CEP panel across CC 2020 - 2025 (CSXS 10-13)
Root: HKCU; Subkey: "Software\Adobe\CSXS.10"; ValueType: string; ValueName: "PlayerDebugMode"; ValueData: "1"; Flags: createvalueifdoesntexist
Root: HKCU; Subkey: "Software\Adobe\CSXS.11"; ValueType: string; ValueName: "PlayerDebugMode"; ValueData: "1"; Flags: createvalueifdoesntexist
Root: HKCU; Subkey: "Software\Adobe\CSXS.12"; ValueType: string; ValueName: "PlayerDebugMode"; ValueData: "1"; Flags: createvalueifdoesntexist
Root: HKCU; Subkey: "Software\Adobe\CSXS.13"; ValueType: string; ValueName: "PlayerDebugMode"; ValueData: "1"; Flags: createvalueifdoesntexist

[Icons]
Name: "{group}\Studio AI"; Filename: "{app}\StudioAI.exe"; Parameters: "gui"
Name: "{group}\Studio AI o'chirish"; Filename: "{uninstallexe}"
Name: "{autodesktop}\Studio AI"; Filename: "{app}\StudioAI.exe"; Parameters: "gui"; Tasks: desktopicon

[Run]
Filename: "{app}\StudioAI.exe"; Parameters: "gui"; Description: "Studio AI dasturini ishga tushirish"; Flags: nowait postinstall skipifsilent
