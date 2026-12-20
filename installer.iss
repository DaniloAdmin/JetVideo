#define AppName "JetVideo Next"
#define AppVersion "2.0.1"
#define Publisher "JetPost"
#define AppSite "https://go.jetvideo.workers.dev/"
#ifndef ToolsDir
  #define ToolsDir "tools"
#endif
#ifndef AppBinary
  #define AppBinary "JetVideo Next.exe"
#endif

#define WhisperFile "ggml-large-v3.bin"
#define WhisperSHA256 "64d182b440b98d5203c4f9bd541544d84c605196c4f7b845dfa11fb23594d1e2"
#define WhisperUrl "https://huggingface.co/ggerganov/whisper.cpp/resolve/5359861c739e955e79d9a303bcbc70fb988958b1/" + WhisperFile
#define WhisperCudaUrl "https://github.com/ggml-org/whisper.cpp/releases/download/b5907/whisper-bin-win-cuda-12.4.0-x64.zip"
#define WhisperCudaHash "34f872ce724ca1ff0a4afca481853e5ee74250f8cb22153e499f953562846039"

[Setup]
AppId={{6934973E-0CF5-479F-AD66-668057DA21BE}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher={#Publisher}
VersionInfoCompany={#Publisher}
VersionInfoVersion={#AppVersion}
AppPublisherURL={#AppSite}
AppSupportURL=https://github.com/DaniloAdmin/JetVideo/issues
DefaultDirName={localappdata}\Programs\JetVideo Next
DefaultGroupName=JetVideo Next
UninstallDisplayIcon={app}\JetVideo Next.exe
UninstallDisplayName={#AppName}
OutputDir=dist
DisableProgramGroupPage=yes
ShowComponentSizes=no
OutputBaseFilename=JetVideo-Setup
Compression=lzma2
ArchiveExtraction=full
SolidCompression=yes
WizardStyle=modern
LicenseFile=LICENSE
PrivilegesRequired=lowest
UsePreviousAppDir=yes
DisableDirPage=no
AllowNoIcons=yes
SetupIconFile=source\icon.ico
SetupLogging=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible

[Languages]
Name: "russian"; MessagesFile: "compiler:Languages\Russian.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"
Name: "ukrainian"; MessagesFile: "compiler:Languages\Ukrainian.isl"

[CustomMessages]
russian.DesktopShortcut=Создать ярлык на рабочем столе
english.DesktopShortcut=Create a desktop shortcut
ukrainian.DesktopShortcut=Створити ярлик на робочому столі
russian.StandardInstall=Базовая установка
english.StandardInstall=Base installation
ukrainian.StandardInstall=Базове встановлення
russian.CustomInstall=Выбор компонентов
english.CustomInstall=Custom installation
ukrainian.CustomInstall=Вибір компонентів
russian.CoreDescription=JetVideo, FFmpeg, справка и Whisper Base
english.CoreDescription=JetVideo, FFmpeg, help, and Whisper Base
ukrainian.CoreDescription=JetVideo, FFmpeg, довідка й Whisper Base
russian.LargeDescription=Whisper Large v3 — распознавание речи (загрузка 3,1 ГБ)
english.LargeDescription=Whisper Large v3 — speech recognition (3.1 GB download)
ukrainian.LargeDescription=Whisper Large v3 — розпізнавання мовлення (завантаження 3,1 ГБ)
russian.CudaDescription=Ускорение Whisper на NVIDIA CUDA (загрузка 736 МБ)
english.CudaDescription=Whisper acceleration with NVIDIA CUDA (736 MB download)
ukrainian.CudaDescription=Прискорення Whisper на NVIDIA CUDA (завантаження 736 МБ)

russian.NvDescription=NVIDIA NVENC — монтаж и экспорт с субтитрами (загрузка 119 МБ)
english.NvDescription=NVIDIA NVENC — montage and subtitle export (119 MB download)
ukrainian.NvDescription=NVIDIA NVENC — монтаж та експорт із субтитрами (завантаження 119 МБ)

[Types]
Name: "standard"; Description: "{cm:StandardInstall}"
Name: "custom"; Description: "{cm:CustomInstall}"; Flags: iscustom

[Components]
Name: "main"; Description: "{cm:CoreDescription}"; Types: standard custom; Flags: fixed
Name: "whisperlarge"; Description: "{cm:LargeDescription}"
Name: "whispercuda"; Description: "{cm:CudaDescription}"

Name: "nvenc"; Description: "{cm:NvDescription}"

[Tasks]
Name: "desktopicon"; Description: "{cm:DesktopShortcut}"; Flags: unchecked

[Files]
Source: "{#AppBinary}"; DestName: "JetVideo Next.exe"; DestDir: "{app}"; Components: main; Flags: ignoreversion
 
Source: "README*.md"; DestDir: "{app}"; Components: main; Flags: ignoreversion
Source: "THIRD_PARTY_NOTICES.md"; DestDir: "{app}"; Components: main; Flags: ignoreversion
Source: "LICENSE"; DestDir: "{app}"; Components: main; Flags: ignoreversion
Source: "COPYRIGHT.md"; DestDir: "{app}"; Components: main; Flags: ignoreversion
Source: "SECURITY.md"; DestDir: "{app}"; Components: main; Flags: ignoreversion
Source: "third_party\*"; DestDir: "{app}\third_party"; Components: main; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "CHANGELOG.md"; DestDir: "{app}\docs"; Components: main; Flags: ignoreversion
Source: "{#ToolsDir}\ffmpeg.exe"; DestDir: "{app}\tools"; Components: main; Flags: ignoreversion
Source: "{#ToolsDir}\balls\*.mp4"; DestDir: "{app}\tools\balls"; Components: main; Flags: ignoreversion
Source: "{#ToolsDir}\ffprobe.exe"; DestDir: "{app}\tools"; Components: main; Flags: ignoreversion
Source: "{#ToolsDir}\whisper\whisper-cli.exe"; DestDir: "{app}\tools\whisper"; Components: main; Flags: ignoreversion
Source: "{#ToolsDir}\whisper\*.dll"; DestDir: "{app}\tools\whisper"; Components: main; Flags: ignoreversion
Source: "{#ToolsDir}\whisper\ggml-base.bin"; DestDir: "{app}\tools\whisper"; Components: main; Flags: ignoreversion
Source: "{#ToolsDir}\whisper\ggml-silero-v5.1.2.bin"; DestDir: "{app}\tools\whisper"; Components: main; Flags: ignoreversion
Source: "{#ToolsDir}\whisper\LICENSE-*.txt"; DestDir: "{app}\tools\whisper"; Components: main; Flags: ignoreversion
Source: "{#ToolsDir}\whisper\PROVENANCE.txt"; DestDir: "{app}\tools\whisper"; Components: main; Flags: ignoreversion
Source: "{#ToolsDir}\whisper\PROVENANCE-Silero.txt"; DestDir: "{app}\tools\whisper"; Components: main; Flags: ignoreversion

Source: "{#ToolsDir}\whisper\PROVENANCE-Large-v3.txt"; DestDir: "{app}\tools\whisper"; Components: whisperlarge; Flags: ignoreversion
Source: "{#WhisperUrl}"; DestName: "{#WhisperFile}"; DestDir: "{app}\tools\whisper"; \
  Components: whisperlarge; ExternalSize: 3_095_033_483; Hash: "{#WhisperSHA256}"; Flags: external download ignoreversion; \
  Check: NeedsModel('{app}\tools\whisper\{#WhisperFile}', '{#WhisperSHA256}')

Source: "{#WhisperCudaUrl}"; DestName: "whisper-cuda.zip"; DestDir: "{app}\tools\whisper-cuda"; \
  Components: whispercuda; ExternalSize: 1_267_053_568; Hash: "{#WhisperCudaHash}"; \
  Excludes: "bench.exe,command.exe,main.exe,parakeet*,llama*,SDL*,stream.exe,test-*,wchess.exe,whisper-bench.exe,whisper-command.exe,whisper-lsp.exe,whisper-quantize.exe,whisper-server.exe,whisper-stream.exe,whisper-talk-llama.exe,whisper-vad-speech-segments.exe,nvblas*,nvrtc*"; \
  Flags: external download extractarchive ignoreversion recursesubdirs

Source: "https://github.com/GyanD/codexffmpeg/releases/download/9.1/ffmpeg-9.1-essentials_build.zip"; DestName: "nvenc.zip"; DestDir: "{app}\tools\nvenc"; \
  Components: nvenc; ExternalSize: 330_000_000; Hash: "b9bbbb3acece000cbeec994f856649354e52c773807841e78908374b24d658fd"; \
  Excludes: "ffplay.exe,ffprobe.exe"; Flags: external download extractarchive ignoreversion recursesubdirs

[Icons]
Name: "{group}\JetVideo Next"; Filename: "{app}\JetVideo Next.exe"
Name: "{autodesktop}\JetVideo Next"; Filename: "{app}\JetVideo Next.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\JetVideo Next.exe"; Description: "{cm:LaunchProgram,{#AppName}}"; WorkingDir: "{app}"; Flags: nowait postinstall skipifsilent

[Code]
procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  Key, Command: String;
begin
  if CurUninstallStep = usUninstall then
  begin
    Key := 'Software\Microsoft\Windows\CurrentVersion\Run';
    if RegQueryStringValue(HKCU, Key, 'JetVideo Next', Command) and
       (CompareText(Command, ExpandConstant('"{app}\JetVideo Next.exe" --windows-startup')) = 0) then
      RegDeleteValue(HKCU, Key, 'JetVideo Next');
  end;
end;

function NeedsModel(const Filename, ExpectedHash: String): Boolean;
var
  Path, ExistingHash: String;
begin
  Path := ExpandConstant(Filename);
  Result := True;
  if FileExists(Path) then
  begin
    try
      ExistingHash := GetSHA256OfFile(Path);
      Result := CompareText(ExistingHash, ExpectedHash) <> 0;
    except
      Log('Could not verify the existing model: ' + Path);
    end;
  end;
end;
