## Download JetVideo 1.2.0 for Windows 10 and 11 (64-bit)

- **[Windows installer](https://github.com/DaniloAdmin/JetVideo/releases/download/v1.2.0/JetVideo-Setup.exe)**. Choose a writable folder. Select Qwen3.5-2B for local assistance, Whisper Large v3 for speech recognition or NVIDIA CUDA for faster transcription. Optional downloads require internet access.
- **[Lightweight ZIP](https://github.com/DaniloAdmin/JetVideo/releases/download/v1.2.0/JetVideo-1.2.0-Windows-x64.zip)**. Extract the entire archive and run JetVideo.exe. Includes Whisper Base.
- **Full portable 7z**. Save [part 1](https://github.com/DaniloAdmin/JetVideo/releases/download/v1.2.0/JetVideo-1.2.0-Windows-x64-Full.7z.001) and [part 2](https://github.com/DaniloAdmin/JetVideo/releases/download/v1.2.0/JetVideo-1.2.0-Windows-x64-Full.7z.002) together. Open .001 in 7-Zip, extract the archive and run JetVideo.exe. Includes Whisper Base, Small and Large v3.

All editions include FFmpeg, FFprobe and Silero. Before upgrading, close JetVideo and back up JetVideo Data and any external workspaces. [Release notes, source and checksums](https://github.com/DaniloAdmin/JetVideo/releases/tag/v1.2.0)

## What's new in 1.2.0

- Per-account activity log with optional caption, hashtag and time approval before sending to Buffer.
- Season folder processing with playback and review of uncertain matches.
- Interrupted task recovery, faster transcription and improved word timing after pauses.

## Upgrading

Keep your previous installation and its data backup until you have verified the new copy. Install over the same directory or extract the portable version into a fresh folder. Keep the installed or portable marker beside JetVideo.exe. Check your selected workspace and WATCH settings before enabling automatic publishing. Windows protects saved service keys for the current user. Moving to another computer may require re-entering them.

The installer downloads selected components separately. CUDA accelerates Whisper transcription. NVIDIA video export requires a separate FFmpeg build with NVENC. Previously edited subtitle drafts are preserved. To apply the new word timing, transcribe the source again after saving any edits as SRT.

Publishing requires a connected TikTok channel in Buffer and a configured Cloudflare R2 bucket. Third-party services have their own terms. Direct TikTok access is experimental and requires separate configuration.

The source ZIP covers all three editions. FFmpeg and dependency sources are separate downloads. Verify each downloaded file with SHA256SUMS.txt. JetVideo is distributed under GPL-3.0-only.
