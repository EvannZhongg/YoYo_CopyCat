#define Product "YoYo CopyCat"
[Setup]
AppId=YoYoCopyCat
AppName={#Product}
AppVersion={#AppVersion}
AppPublisher={#Author}
AppPublisherURL={#Repository}
AppSupportURL={#Repository}/issues
AppUpdatesURL={#Repository}/releases
VersionInfoVersion={#AppVersion}
VersionInfoDescription={#Product} Setup
PrivilegesRequired=lowest
ArchitecturesAllowed={#Arch}
DefaultDirName={localappdata}\Programs\{#Product}
DisableDirPage=no
DisableProgramGroupPage=yes
DisableReadyPage=no
WizardStyle=modern
SetupIconFile={#Logo}
WizardSmallImageFile=web\logo.png
WizardImageFile=web\logo.png
LicenseFile=LICENSE
UninstallDisplayIcon={app}\{#Cli}
CreateUninstallRegKey=not IsTestInstall
Compression=lzma2/normal
SolidCompression=yes
CloseApplications=no
RestartApplications=no

[Languages]
Name: "zh"; MessagesFile: "compiler:Languages\ChineseSimplified.isl"
Name: "en"; MessagesFile: "compiler:Default.isl"

[CustomMessages]
zh.InvalidFolder=请选择空文件夹或已有的 YoYo CopyCat 安装目录。
en.InvalidFolder=Choose an empty folder or an existing YoYo CopyCat installation.
zh.InUse=请先从系统托盘退出 YoYo CopyCat，等待解析完成后重试。
en.InUse=Quit YoYo CopyCat from the system tray and wait for analysis to finish before retrying.
zh.Description=请选择个人可写目录。视频、回放与工作区将保存在此处。
en.Description=Choose a writable folder for the app, videos, replays and workspace.

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
Source: "{#Bundle}\{#Cli}"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#Bundle}\.copycat-install"; DestDir: "{app}"; Flags: ignoreversion uninsneveruninstall
Source: "{#Bundle}\_internal\*"; DestDir: "{app}\_internal"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "LICENSE"; DestDir: "{app}"; DestName: "LICENSE.txt"; Flags: ignoreversion

[Icons]
Name: "{userprograms}\{#Product}"; Filename: "{app}\{#Cli}"; WorkingDir: "{app}"; Check: not IsTestInstall
Name: "{userdesktop}\{#Product}"; Filename: "{app}\{#Cli}"; WorkingDir: "{app}"; Tasks: desktopicon; Check: not IsTestInstall

[Run]
Filename: "{app}\{#Cli}"; Description: "{cm:LaunchProgram,{#Product}}"; WorkingDir: "{app}"; Flags: nowait postinstall skipifsilent

[Code]
function IsTestInstall: Boolean;
begin
  Result := ExpandConstant('{param:VERIFY|0}') = '1';
end;

procedure InitializeWizard;
begin
  WizardForm.WizardBitmapImage2.Height := WizardForm.WizardBitmapImage2.Width;
  WizardForm.WizardBitmapImage2.Top := ScaleY(40);
  WizardForm.SelectDirLabel.Caption := CustomMessage('Description');
end;

function Busy(FileName: String): Boolean;
var
  Stream: TFileStream;
begin
  Result := False;
  if FileExists(FileName) then
    try
      Stream := TFileStream.Create(FileName, fmOpenReadWrite or fmShareExclusive);
      Stream.Free;
    except
      Result := True;
    end;
end;

function HasFiles(Folder: String): Boolean;
var
  Entry: TFindRec;
begin
  Result := False;
  if FindFirst(AddBackslash(Folder) + '*', Entry) then
    try
      repeat
        if (Entry.Name <> '.') and (Entry.Name <> '..') then begin
          Result := True;
          Break;
        end;
      until not FindNext(Entry);
    finally
      FindClose(Entry);
    end;
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Folder: String;
begin
  Folder := WizardDirValue;
  Result := '';
  if not FileExists(AddBackslash(Folder) + '.copycat-install') and HasFiles(Folder) then
    Result := CustomMessage('InvalidFolder')
  else if Busy(AddBackslash(Folder) + '{#Cli}') then
    Result := CustomMessage('InUse');
end;

function InitializeUninstall: Boolean;
begin
  Result := not Busy(ExpandConstant('{app}\{#Cli}'));
  if not Result then
    SuppressibleMsgBox(CustomMessage('InUse'), mbError, MB_OK, IDOK);
end;
