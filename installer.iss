#define AppName "JetVideo | AutoPost"
#define AppVersion "1.2.0"
#define Publisher "JetPost"
#define AppSite "https://go.jetvideo.workers.dev/"
#ifndef ToolsDir
  #define ToolsDir "..\tools"
#endif
#ifndef AppBinary
  #define AppBinary "dist\JetVideo.exe"
#endif

#define QwenFile "Qwen3.5-2B-Q4_K_M.gguf"
#define QwenSHA256 "e93ea852762136ee18062890fdae2ca73fe18e363708da77a7222b21b7649574"
#define QwenUrl "https://huggingface.co/Xylolabs/Qwen3.5-2B-GGUF/resolve/d79de7f1e37a42a641217af530efc8fdd1f8bcab/" + QwenFile
#define WhisperFile "ggml-large-v3.bin"
#define WhisperSHA256 "64d182b440b98d5203c4f9bd541544d84c605196c4f7b845dfa11fb23594d1e2"
#define WhisperUrl "https://huggingface.co/ggerganov/whisper.cpp/resolve/5359861c739e955e79d9a303bcbc70fb988958b1/" + WhisperFile
#define WhisperCudaUrl "https://github.com/ggml-org/whisper.cpp/releases/download/b5907/whisper-bin-win-cuda-12.4.0-x64.zip"
#define WhisperCudaHash "34f872ce724ca1ff0a4afca481853e5ee74250f8cb22153e499f953562846039"

[Setup]
AppId={{8AD67C8F-E442-44D7-9B97-B78D94FE0101}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher={#Publisher}
VersionInfoCompany={#Publisher}
VersionInfoVersion={#AppVersion}
AppPublisherURL={#AppSite}
AppSupportURL=https://github.com/DaniloAdmin/JetVideo/issues
DefaultDirName={localappdata}\Programs\JetVideo
DefaultGroupName=JetVideo
UninstallDisplayIcon={app}\JetVideo.exe
UninstallDisplayName={#AppName}
OutputDir=dist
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
SetupIconFile=icon.ico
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
russian.QwenDescription=Qwen3.5-2B — локальный помощник (загрузка 1,3 ГБ)
english.QwenDescription=Qwen3.5-2B — local assistant (1.3 GB download)
ukrainian.QwenDescription=Qwen3.5-2B — локальний помічник (завантаження 1,3 ГБ)
russian.LargeDescription=Whisper Large v3 — распознавание речи (загрузка 3,1 ГБ)
english.LargeDescription=Whisper Large v3 — speech recognition (3.1 GB download)
ukrainian.LargeDescription=Whisper Large v3 — розпізнавання мовлення (завантаження 3,1 ГБ)
russian.CudaDescription=Ускорение Whisper на NVIDIA CUDA (загрузка 736 МБ)
english.CudaDescription=Whisper acceleration with NVIDIA CUDA (736 MB download)
ukrainian.CudaDescription=Прискорення Whisper на NVIDIA CUDA (завантаження 736 МБ)

[Types]
Name: "standard"; Description: "{cm:StandardInstall}"
Name: "custom"; Description: "{cm:CustomInstall}"; Flags: iscustom

[Components]
Name: "main"; Description: "{cm:CoreDescription}"; Types: standard custom; Flags: fixed
Name: "qwen"; Description: "{cm:QwenDescription}"
Name: "whisperlarge"; Description: "{cm:LargeDescription}"
Name: "whispercuda"; Description: "{cm:CudaDescription}"

[Tasks]
Name: "desktopicon"; Description: "{cm:DesktopShortcut}"; Flags: unchecked

[Files]
Source: "{#AppBinary}"; DestDir: "{app}"; Components: main; Flags: ignoreversion
Source: "JetVideo.portable"; DestDir: "{app}"; DestName: "JetVideo.installed"; Components: main; Flags: ignoreversion
 
Source: "README*.md"; DestDir: "{app}"; Components: main; Flags: ignoreversion
Source: "THIRD_PARTY_NOTICES.md"; DestDir: "{app}"; Components: main; Flags: ignoreversion
Source: "LICENSE"; DestDir: "{app}"; Components: main; Flags: ignoreversion
Source: "COPYRIGHT.md"; DestDir: "{app}"; Components: main; Flags: ignoreversion
Source: "SECURITY.md"; DestDir: "{app}"; Components: main; Flags: ignoreversion
Source: ".env.example"; DestDir: "{app}"; Components: main; Flags: ignoreversion
Source: "starter_config.json"; DestDir: "{app}"; Components: main; Flags: ignoreversion
Source: "third_party\*"; DestDir: "{app}\third_party"; Components: main; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "docs\*.md"; DestDir: "{app}\docs"; Components: main; Flags: ignoreversion
Source: "docs\r2-images\*.png"; DestDir: "{app}\docs\r2-images"; Components: main; Flags: ignoreversion
Source: "docs\buffer-images\*.png"; DestDir: "{app}\docs\buffer-images"; Components: main; Flags: ignoreversion
Source: "{#ToolsDir}\ffmpeg.exe"; DestDir: "{app}\tools"; Components: main; Flags: ignoreversion
Source: "{#ToolsDir}\ffprobe.exe"; DestDir: "{app}\tools"; Components: main; Flags: ignoreversion
Source: "{#ToolsDir}\whisper\whisper-cli.exe"; DestDir: "{app}\tools\whisper"; Components: main; Flags: ignoreversion
Source: "{#ToolsDir}\whisper\*.dll"; DestDir: "{app}\tools\whisper"; Components: main; Flags: ignoreversion
Source: "{#ToolsDir}\whisper\ggml-base.bin"; DestDir: "{app}\tools\whisper"; Components: main; Flags: ignoreversion
Source: "{#ToolsDir}\whisper\ggml-silero-v5.1.2.bin"; DestDir: "{app}\tools\whisper"; Components: main; Flags: ignoreversion
Source: "{#ToolsDir}\whisper\LICENSE-*.txt"; DestDir: "{app}\tools\whisper"; Components: main; Flags: ignoreversion
Source: "{#ToolsDir}\whisper\PROVENANCE.txt"; DestDir: "{app}\tools\whisper"; Components: main; Flags: ignoreversion
Source: "{#ToolsDir}\whisper\PROVENANCE-Silero.txt"; DestDir: "{app}\tools\whisper"; Components: main; Flags: ignoreversion

Source: "{#ToolsDir}\qwen\LICENSE-Qwen.txt"; DestDir: "{app}\tools\qwen"; Components: qwen; Flags: ignoreversion
Source: "{#ToolsDir}\qwen\NOTICE-Qwen.txt"; DestDir: "{app}\tools\qwen"; Components: qwen; Flags: ignoreversion
Source: "third_party\qwen\PROVENANCE.txt"; DestDir: "{app}\tools\qwen"; Components: qwen; Flags: ignoreversion
Source: "{#ToolsDir}\qwen\runtime\llama-server.exe"; DestDir: "{app}\tools\qwen\runtime"; Components: qwen; Flags: ignoreversion
Source: "{#ToolsDir}\qwen\runtime\*.dll"; DestDir: "{app}\tools\qwen\runtime"; Components: qwen; Flags: ignoreversion
Source: "{#ToolsDir}\qwen\runtime\LICENSE-*"; DestDir: "{app}\tools\qwen\runtime"; Components: qwen; Flags: ignoreversion
Source: "{#QwenUrl}"; DestName: "{#QwenFile}"; DestDir: "{app}\tools\qwen"; \
  Components: qwen; ExternalSize: 1_339_752_288; Hash: "{#QwenSHA256}"; Flags: external download ignoreversion; \
  Check: NeedsModel('{app}\tools\qwen\{#QwenFile}', '{#QwenSHA256}')

Source: "{#ToolsDir}\whisper\PROVENANCE-Large-v3.txt"; DestDir: "{app}\tools\whisper"; Components: whisperlarge; Flags: ignoreversion
Source: "{#WhisperUrl}"; DestName: "{#WhisperFile}"; DestDir: "{app}\tools\whisper"; \
  Components: whisperlarge; ExternalSize: 3_095_033_483; Hash: "{#WhisperSHA256}"; Flags: external download ignoreversion; \
  Check: NeedsModel('{app}\tools\whisper\{#WhisperFile}', '{#WhisperSHA256}')

Source: "{#WhisperCudaUrl}"; DestName: "whisper-cuda.zip"; DestDir: "{app}\tools\whisper-cuda"; \
  Components: whispercuda; ExternalSize: 1_267_053_568; Hash: "{#WhisperCudaHash}"; \
  Excludes: "bench.exe,command.exe,main.exe,parakeet*,llama*,SDL*,stream.exe,test-*,wchess.exe,whisper-bench.exe,whisper-command.exe,whisper-lsp.exe,whisper-quantize.exe,whisper-server.exe,whisper-stream.exe,whisper-talk-llama.exe,whisper-vad-speech-segments.exe,nvblas*,nvrtc*"; \
  Flags: external download extractarchive ignoreversion recursesubdirs

[Icons]
Name: "{group}\JetVideo"; Filename: "{app}\JetVideo.exe"
Name: "{autodesktop}\JetVideo"; Filename: "{app}\JetVideo.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\JetVideo.exe"; Description: "{cm:LaunchProgram,{#AppName}}"; WorkingDir: "{app}"; Flags: nowait postinstall skipifsilent

[Code]
procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  Key, Command: String;
begin
  if CurUninstallStep = usUninstall then
  begin
    Key := 'Software\Microsoft\Windows\CurrentVersion\Run';
    if RegQueryStringValue(HKCU, Key, 'JetVideo', Command) and
       (CompareText(Command, ExpandConstant('"{app}\JetVideo.exe" --windows-startup')) = 0) then
      RegDeleteValue(HKCU, Key, 'JetVideo');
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
      if (CompareText(ExpectedHash, '{#QwenSHA256}') = 0) and
         (CompareText(ExistingHash, '2995b2b0b92054d7f538147f9504a774fd44bc2ce3a3119da447f19d9a57c20d') = 0) then
        Result := False;
    except
      Log('Could not verify the existing model: ' + Path);
    end;
  end;
end;
