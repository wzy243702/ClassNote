#ifndef AppDist
  #define AppDist "..\workplace\release-build\dist\ClassNote"
#endif
#ifndef AppVersion
  #error "Pass AppVersion from packaging/build.py"
#endif
#ifndef AppNumericVersion
  #define AppNumericVersion AppVersion
#endif
#ifndef AppIdentity
  #define AppIdentity "{{34D6E409-5EAA-4F29-B241-2F8D709B7312}"
#endif
#ifndef ReleaseOutput
  #define ReleaseOutput "..\workplace\candidates"
#endif
[Setup]
AppId={#AppIdentity}
AppName=课记 ClassNote
AppVersion={#AppVersion}
AppVerName=课记 ClassNote {#AppVersion}
AppPublisher=ClassNote contributors
AppPublisherURL=https://github.com/wzy243702/ClassNote
AppSupportURL=https://github.com/wzy243702/ClassNote/issues
DefaultDirName={localappdata}\Programs\ClassNote
DefaultGroupName=课记 ClassNote
PrivilegesRequired=lowest
ArchitecturesAllowed=x64os
ArchitecturesInstallIn64BitMode=x64os
MinVersion=10.0.10240
LicenseFile=..\docs\安装许可.md
InfoAfterFile=..\docs\安装提示.md
OutputDir={#ReleaseOutput}
OutputBaseFilename=ClassNote-{#AppVersion}-windows-x64-setup
SetupIconFile=..\assets\classnote.ico
UninstallDisplayIcon={app}\ClassNote.exe
UninstallDisplayName=课记 ClassNote
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
DisableProgramGroupPage=yes
CloseApplications=yes
RestartApplications=no
VersionInfoVersion={#AppNumericVersion}
[Languages]
Name: "chinesesimp"; MessagesFile: "ChineseSimplified.isl"
[Tasks]
Name: "desktopicon"; Description: "创建桌面快捷方式"; Flags: checkedonce
[Files]
Source: "{#AppDist}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
[Icons]
Name: "{group}\课记 ClassNote"; Filename: "{app}\ClassNote.exe"
Name: "{autodesktop}\课记 ClassNote"; Filename: "{app}\ClassNote.exe"; Tasks: desktopicon
[Run]
Filename: "{app}\ClassNote.exe"; Description: "启动课记 ClassNote"; Flags: nowait postinstall skipifsilent
; No UninstallDelete or data/model/config file entries: user content stays outside {app}.
