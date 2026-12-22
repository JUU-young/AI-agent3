; Inno Setup 설치 파일 설정 — dist\ActivityRecord 폴더를 '활동기록-설치.exe' 하나로 묶는다
;   iscc packaging\installer.iss
; 관리자 권한 없이 내 사용자 폴더에 설치한다 (학교 · 공용 PC 에서도 설치할 수 있게)
#define AppVersion GetEnv("APP_VERSION")
#if AppVersion == ""
  #define AppVersion "0.1.0"
#endif

[Setup]
AppId={{6F2B7C1E-4E1A-4C35-9D7B-6A2E5B1C9A41}
AppName=활동 기록
AppVersion={#AppVersion}
AppPublisher=활동 기록
DefaultDirName={localappdata}\Programs\ActivityRecord
DefaultGroupName=활동 기록
PrivilegesRequired=lowest
OutputDir=..\dist
OutputBaseFilename=활동기록-설치-{#AppVersion}
SetupIconFile=app.ico
UninstallDisplayIcon={app}\ActivityRecord.exe
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
DisableProgramGroupPage=yes

[Languages]
Name: "korean"; MessagesFile: "compiler:Languages\Korean.isl"

[Tasks]
Name: "desktopicon"; Description: "바탕화면에 아이콘 만들기"; GroupDescription: "아이콘:"

[Files]
Source: "..\dist\ActivityRecord\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{group}\활동 기록"; Filename: "{app}\ActivityRecord.exe"
Name: "{group}\활동 기록 지우기"; Filename: "{uninstallexe}"
Name: "{userdesktop}\활동 기록"; Filename: "{app}\ActivityRecord.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\ActivityRecord.exe"; Description: "지금 활동 기록 실행하기"; Flags: nowait postinstall skipifsilent

; 프로그램을 지워도 기록(%APPDATA%\ActivityRecord)과 AI 모델(Ollama)은 남긴다
