; Inno Setup скрипт сборки установщика Mike-Setup.exe (Windows)
#define MyAppName "Mike"
#define MyAppVersion "1.0.0"
#define MyAppExeName "Mike.exe"

[Setup]
AppId={{8F9D4E1A-5B2C-4A8D-9C61-4E2B7A1C9D01}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
DefaultDirName={localappdata}\Programs\Mike
DefaultGroupName=Mike
OutputDir=..\dist\installer
OutputBaseFilename=Mike-Setup
Compression=lzma2
SolidCompression=yes
PrivilegesRequired=lowest
UninstallDisplayIcon={app}\{#MyAppExeName}
WizardStyle=modern
CloseApplications=yes
RestartApplications=no

[Languages]
Name: "russian"; MessagesFile: "compiler:Languages\Russian.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Создать ярлык на рабочем столе"; GroupDescription: "Дополнительно:"
Name: "autostart"; Description: "Тихий запуск Mike вместе с Windows"; GroupDescription: "Дополнительно:"

[Files]
Source: "..\dist\Mike\*"; DestDir: "{app}"; Excludes: "*.db,*.db-wal,*.db-shm,settings.json,memory.json,notes.md,history.json,*.secret"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\Mike"; Filename: "{app}\{#MyAppExeName}"; Parameters: "--show"
Name: "{group}\Мастер настройки Mike"; Filename: "{app}\{#MyAppExeName}"; Parameters: "--setup"
Name: "{autodesktop}\Mike"; Filename: "{app}\{#MyAppExeName}"; Parameters: "--show"; Tasks: desktopicon
Name: "{userstartup}\Mike"; Filename: "{app}\{#MyAppExeName}"; Tasks: autostart

[Run]
Filename: "{app}\{#MyAppExeName}"; Parameters: "--setup"; Description: "Запустить мастер настройки Mike (проверка Ollama и голоса)"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
; Пользовательские данные (чаты, проекты, память, settings.json, база знаний) сохраняются при удалении!
Type: files; Name: "{app}\*.log"
