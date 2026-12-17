; Inno Setup 6 스크립트 (선택 사항) - dist\SemanticFileSearch 폴더를 설치 프로그램으로 패키징
; 사용: 먼저 packaging\build.ps1 [-BundleModel] 실행 후  ISCC.exe /DAppVersion=<버전> packaging\installer.iss
;       (build.ps1 가 마지막에 정확한 명령을 출력한다. /DAppVersion 생략 시 아래 기본값 사용)
#define AppName "SemanticFileSearch"
#ifndef AppVersion
  #define AppVersion "0.3.0"
#endif
#define SourceDir "..\dist\SemanticFileSearch"

[Setup]
AppId={{8E0B6C1C-4C5B-4F4C-9C1E-5F1D2A7B3E10}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher=Local
DefaultDirName={autopf}\{#AppName}
DefaultGroupName={#AppName}
OutputDir=..\dist
OutputBaseFilename={#AppName}-{#AppVersion}-setup
Compression=lzma2/max
SolidCompression=yes
ArchitecturesInstallIn64BitMode=x64compatible
PrivilegesRequiredOverridesAllowed=dialog
WizardStyle=modern
SetupIconFile=app.ico
UninstallDisplayIcon={app}\SemanticFileSearch.exe

[Languages]
Name: "korean"; MessagesFile: "compiler:Languages\Korean.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Files]
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\의미 기반 파일 검색"; Filename: "{app}\SemanticFileSearch.exe"
Name: "{autodesktop}\의미 기반 파일 검색"; Filename: "{app}\SemanticFileSearch.exe"; Tasks: desktopicon

[Tasks]
Name: "desktopicon"; Description: "바탕 화면 바로 가기 만들기"; GroupDescription: "추가 작업:"

[Run]
Filename: "{app}\SemanticFileSearch.exe"; Description: "지금 실행"; Flags: nowait postinstall skipifsilent
