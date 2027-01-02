; RenpyBox Windows Installer Script (Inno Setup 6)
; 单次流式解压到目标目录，实时显示「正在提取文件...」与当前文件路径，避免 NSIS 二次拷贝。

#ifndef AppVersion
  #define AppVersion "0.11.0"
#endif
#ifndef AppNumericVersion
  #define AppNumericVersion "0.11.0.0"
#endif
#ifndef AppExeName
  #define AppExeName "RenpyBox.exe"
#endif
#ifndef SourceDir
  #define SourceDir "..\release\win-unpacked"
#endif
#ifndef OutputDir
  #define OutputDir "..\release"
#endif
#ifndef OutputBaseFilename
  #define OutputBaseFilename "RenpyBox-" + AppVersion + "-x64"
#endif
#ifndef IconFile
  #define IconFile "..\..\resource\icon.ico"
#endif

[Setup]
; 使用独立 Inno AppId（区别于旧版 NSIS 的裸 GUID），便于迁移清理旧 NSIS 卸载项
AppId={{D64845D3-090E-58A1-A7F4-37427B7B00D2}
AppName=RenpyBox
AppVersion={#AppVersion}
AppVerName=RenpyBox {#AppVersion}
AppPublisher=dclef
AppPublisherURL=https://github.com/Dclef/renpybox
AppSupportURL=https://github.com/Dclef/renpybox/issues
AppUpdatesURL=https://github.com/Dclef/renpybox/releases
VersionInfoVersion={#AppNumericVersion}
VersionInfoProductName=RenpyBox
VersionInfoProductVersion={#AppNumericVersion}
DefaultDirName={code:GetDefaultDir}
UsePreviousAppDir=yes
DefaultGroupName=RenpyBox
AllowNoIcons=yes
DisableProgramGroupPage=yes
DisableDirPage=no
DisableReadyPage=no
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
SetupIconFile={#IconFile}
UninstallDisplayIcon={app}\resources\renpybox\icon.ico
UninstallDisplayName=RenpyBox {#AppVersion}
OutputDir={#OutputDir}
OutputBaseFilename={#OutputBaseFilename}
; lzma2/normal + SolidCompression 兼顾紧凑体积与高速单次流式解压；4 线程加快 CI 打包速度
Compression=lzma2/normal
SolidCompression=yes
LZMAUseSeparateProcess=yes
LZMANumBlockThreads=4
WizardStyle=modern
ChangesAssociations=yes
CloseApplications=yes
CloseApplicationsFilter=*.exe,*.dll,*.pyd
RestartApplications=no
ShowLanguageDialog=auto
LanguageDetectionMethod=uilanguage

[Languages]
#ifdef ChineseIslFile
Name: "chinesesimplified"; MessagesFile: "{#ChineseIslFile}"
#endif
Name: "english"; MessagesFile: "compiler:Default.isl"

[CustomMessages]
english.RboxFileDescription=RenpyBox Project Snapshot
english.CleaningOldVersion=Removing previous RenpyBox installation...
#ifdef ChineseIslFile
chinesesimplified.RboxFileDescription=RenpyBox 工程文件（翻译缓存与项目设置快照）
chinesesimplified.CleaningOldVersion=正在清理旧版本 RenpyBox 文件...
#endif

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"
Name: "fileassoc"; Description: "{cm:AssocFileExtension,RenpyBox,.rbox}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\RenpyBox"; Filename: "{app}\{#AppExeName}"; IconFilename: "{app}\resources\renpybox\icon.ico"
Name: "{autodesktop}\RenpyBox"; Filename: "{app}\{#AppExeName}"; IconFilename: "{app}\resources\renpybox\icon.ico"; Tasks: desktopicon

[Registry]
Root: HKA; Subkey: "Software\Classes\.rbox"; ValueType: string; ValueName: ""; ValueData: "RenpyBox.Project"; Flags: uninsdeletevalue; Tasks: fileassoc
Root: HKA; Subkey: "Software\Classes\RenpyBox.Project"; ValueType: string; ValueName: ""; ValueData: "{cm:RboxFileDescription}"; Flags: uninsdeletekey; Tasks: fileassoc
Root: HKA; Subkey: "Software\Classes\RenpyBox.Project\DefaultIcon"; ValueType: string; ValueName: ""; ValueData: "{app}\resources\renpybox\icon.ico,0"; Tasks: fileassoc
Root: HKA; Subkey: "Software\Classes\RenpyBox.Project\shell\open\command"; ValueType: string; ValueName: ""; ValueData: """{app}\{#AppExeName}"" ""%1"""; Tasks: fileassoc

[Run]
Filename: "{app}\{#AppExeName}"; Description: "{cm:LaunchProgram,RenpyBox}"; Flags: nowait postinstall skipifsilent

[Code]
const
  LegacyNsisAppKey = 'Software\d64845d3-090e-58a1-a7f4-37427b7b00d2';
  LegacyNsisUninstallKey = 'Software\Microsoft\Windows\CurrentVersion\Uninstall\d64845d3-090e-58a1-a7f4-37427b7b00d2';

function StripQuotesAndTrim(const S: String): String;
var
  T: String;
begin
  T := Trim(S);
  while (Length(T) >= 2) and (T[1] = '"') and (T[Length(T)] = '"') do
    T := Trim(Copy(T, 2, Length(T) - 2));
  Result := T;
end;

function GetLegacyNsisDirParam: String;
var
  CmdTail, UpperTail, RawVal: String;
  Idx, SwitchIdx: Integer;
begin
  Result := '';
  CmdTail := GetCmdTail;
  UpperTail := UpperCase(CmdTail);
  Idx := Pos('/D=', UpperTail);
  if Idx = 0 then
    Exit;
  if (Idx > 1) and (UpperTail[Idx - 1] <> ' ') then
    Exit;
  RawVal := Copy(CmdTail, Idx + 3, Length(CmdTail));
  // 去掉 Inno Setup 内部附加开关（如 /SL5=、/SPAWNWND=），保留旧版更新器传入的完整目录路径
  SwitchIdx := Pos(' /', RawVal);
  if SwitchIdx > 0 then
    RawVal := Copy(RawVal, 1, SwitchIdx - 1);
  Result := StripQuotesAndTrim(RawVal);
end;

function GetLegacyNsisInstallDir: String;
var
  Dir: String;
begin
  Result := '';
  if RegQueryStringValue(HKCU, LegacyNsisAppKey, 'InstallLocation', Dir) and (Trim(Dir) <> '') then
  begin
    Result := StripQuotesAndTrim(Dir);
    Exit;
  end;
  if RegQueryStringValue(HKLM, LegacyNsisAppKey, 'InstallLocation', Dir) and (Trim(Dir) <> '') then
  begin
    Result := StripQuotesAndTrim(Dir);
    Exit;
  end;
  if RegQueryStringValue(HKCU, LegacyNsisUninstallKey, 'InstallLocation', Dir) and (Trim(Dir) <> '') then
  begin
    Result := StripQuotesAndTrim(Dir);
    Exit;
  end;
  if RegQueryStringValue(HKLM, LegacyNsisUninstallKey, 'InstallLocation', Dir) and (Trim(Dir) <> '') then
  begin
    Result := StripQuotesAndTrim(Dir);
    Exit;
  end;
end;

function GetDefaultDir(Param: String): String;
var
  Dir: String;
begin
  Dir := GetLegacyNsisDirParam;
  if Dir <> '' then
  begin
    Result := Dir;
    Exit;
  end;
  Dir := GetLegacyNsisInstallDir;
  if Dir <> '' then
  begin
    Result := Dir;
    Exit;
  end;
  Result := ExpandConstant('{autopf}\RenpyBox');
end;

procedure CleanupLegacyNsisInstall(const TargetDir: String);
var
  LegacyUninstaller, ScopeArg: String;
  ResultCode: Integer;
begin
  LegacyUninstaller := AddBackslash(TargetDir) + 'Uninstall RenpyBox.exe';
  if not FileExists(LegacyUninstaller) then
    Exit;
  if not WizardSilent then
  begin
    WizardForm.StatusLabel.Caption := ExpandConstant('{cm:CleaningOldVersion}');
    WizardForm.FilenameLabel.Caption := LegacyUninstaller;
  end;
  if IsAdminInstallMode then
    ScopeArg := '/allusers'
  else
    ScopeArg := '/currentuser';
  // _?= 让旧版 NSIS 卸载程序同步原地执行完毕，避免与新文件解压争用目录，同时清理旧卸载注册表项
  Exec(LegacyUninstaller, ScopeArg + ' /S _?=' + TargetDir, '', SW_HIDE, ewWaitUntilTerminated, ResultCode);
  DeleteFile(LegacyUninstaller);
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  if CurStep = ssInstall then
    CleanupLegacyNsisInstall(ExpandConstant('{app}'));
end;
