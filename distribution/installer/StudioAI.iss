#define MyAppName "Studio AI"
#define MyAppVersion "0.0.1"
#define MyAppPublisher "Karimov Production"

[Setup]
AppId={{D4B6B3B8-2B27-4D51-9E13-7A9E1A0E61D4}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={localappdata}\Programs\Studio AI
DefaultGroupName=Studio AI
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64
ArchitecturesInstallIn64BitMode=x64
OutputDir=..\..\dist
OutputBaseFilename=StudioAI-Beta-v0.0.1-Windows-x64-Setup
Compression=lzma2/ultra64
SolidCompression=yes
WizardStyle=modern
Uninstallable=yes
UninstallDisplayIcon={app}\StudioAI.exe
ShowLanguageDialog=yes

[Languages]
Name: "uz"; MessagesFile: "compiler:Default.isl,Uzbek.isl"
Name: "en"; MessagesFile: "compiler:Default.isl"
Name: "ru"; MessagesFile: "compiler:Languages\Russian.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalOptions}"; Flags: unchecked
Name: "language_en"; Description: "{cm:InstallEnglish}"; GroupDescription: "{cm:LanguagePacks}"; Flags: unchecked
Name: "language_ru"; Description: "{cm:InstallRussian}"; GroupDescription: "{cm:LanguagePacks}"; Flags: unchecked

[Files]
Source: "..\..\dist\StudioAI\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\locales\en.json"; DestDir: "{app}\locales"; Flags: ignoreversion; Tasks: language_en
Source: "..\locales\ru.json"; DestDir: "{app}\locales"; Flags: ignoreversion; Tasks: language_ru

[Icons]
Name: "{group}\Studio AI"; Filename: "{app}\StudioAI.exe"; WorkingDir: "{app}"
Name: "{autodesktop}\Studio AI"; Filename: "{app}\StudioAI.exe"; WorkingDir: "{app}"; Tasks: desktopicon

[Run]
Filename: "{app}\StudioAI.exe"; Description: "{cm:LaunchProgram,Studio AI}"; WorkingDir: "{app}"; Flags: nowait postinstall skipifsilent

[CustomMessages]
uz.CreateDesktopIcon=Ish stolida Studio AI yorlig'ini yaratish
en.CreateDesktopIcon=Create a Studio AI desktop shortcut
ru.CreateDesktopIcon=Создать ярлык Studio AI на рабочем столе
uz.AdditionalOptions=Qo'shimcha sozlamalar:
en.AdditionalOptions=Additional options:
ru.AdditionalOptions=Дополнительные параметры:
uz.LanguagePacks=Qo'shimcha dastur tillari:
en.LanguagePacks=Optional desktop languages:
ru.LanguagePacks=Дополнительные языки приложения:
uz.InstallEnglish=Ingliz tilini qo'shish
en.InstallEnglish=Install English language pack
ru.InstallEnglish=Установить английский язык
uz.InstallRussian=Rus tilini qo'shish
en.InstallRussian=Install Russian language pack
ru.InstallRussian=Установить русский язык

[Code]
function SelectedAppLanguage: String;
begin
  if WizardIsTaskSelected('language_en') then
    Result := 'en'
  else if WizardIsTaskSelected('language_ru') then
    Result := 'ru'
  else
    Result := 'uz';
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  SettingsDir: String;
  SettingsFile: String;
  LanguageCode: String;
begin
  if CurStep = ssPostInstall then
  begin
    SettingsDir := ExpandConstant('{localappdata}\StudioAI\Settings');
    ForceDirectories(SettingsDir);
    SettingsFile := SettingsDir + '\language.json';
    LanguageCode := SelectedAppLanguage();
    SaveStringToFile(SettingsFile, '{"language":"' + LanguageCode + '"}', False);
  end;
end;
