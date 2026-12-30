# JetVideo Next

[English](README.md) · [Українська](README.uk.md) · [Русский](README.ru.md)

Turn longer videos into vertical clips on Windows. Apply a banner to a batch, add offline Whisper captions and schedule TikTok posts with Buffer, Post for Me or Zernio.

**[Download Setup · Windows x64](https://github.com/DaniloAdmin/JetVideo/releases/download/v2.1.1/JetVideo-Setup.exe)** · [Portable ZIP](https://github.com/DaniloAdmin/JetVideo/releases/download/v2.1.1/JetVideo-Next-2.1.1-Windows-x64.zip) · [SHA-256](https://github.com/DaniloAdmin/JetVideo/releases/download/v2.1.1/SHA256SUMS.txt)

## New in 2.1.1

- **Video banner audio.** In «Нарезка» → «Баннеры», choose «Поверх видео» and enable banner audio. Set the banner volume from 1% to 150%. Keep, lower or mute the original sound during the insert. JetVideo restores the original level afterwards.
- **Listen before export.** «Послушать» previews one banner with the first audio track for up to 12 seconds. The banner duration defaults to the video file's length.
- **Multiple tracks.** Overlay exports keep separate audio tracks. Overlapping inserts reduce the original sound only once. Images and videos without an audio track leave the original volume unchanged.

**Already have finished clips?** For one file use «На весь ролик». For a batch, click «Применить к нарезке», set the part length longer than the longest clip, then click «Выбрать несколько». JetVideo processes the selected files in order. Choose a banner start time within each clip.

**Updating from 2.1.0 or 2.0.1.** Click the version in the footer, download the update, save work, stop WATCH and confirm the restart. Profiles, models and settings are preserved. From 2.0.0, use Setup.

## New in 2.1.0

- Choose a provider per account and run WATCH across all three. Buffer uses Cloudflare R2. Post for Me and Zernio accept direct uploads.
- Review Zernio videos in one window. Choose visibility and confirm each post while earlier uploads run. Keep the window open until the queue finishes. Check Zernio before retrying a failed upload.
- WATCH waits for earlier files to finish copying. Pause clips in ready, reset approvals or move files to ready/removed.
- Find highlights locally, review film credits and inserts, and refine scene boundaries before splitting. Film suggestions can span up to five minutes.
- Search anime by title, label individual episodes and use optional backgrounds, loops and subtitles. Check settings before rendering.
- Recover interrupted work, undo and redo edits, and select the latest split results separately. Updated diagnostics, help and per-account own-brand disclosure for Buffer.

## New in 2.0.1

- **In-app updates.** Click the version in the lower right or wait for the startup or 12-hour check. Download the update, save your work, stop WATCH and confirm the restart. The package replaces the app and loops while keeping profiles, models and GPU components.
- **PC benchmark.** Use the CPU icon for a short test and recommendations. Guided editing estimates processing time and disk space.
- **15 built-in loops.** Shuffle them across your project in either editor or use your own video.
- **Per-account covers.** Choose a frame or image and add {part}, {season} and {episode}. Image covers become part of the upload copy. The platform controls the final thumbnail.
- **Multiple Buffer connections.** Assign each profile a connection and run WATCH across them.
- **Cloudflare R2.** JetVideo checks the selected bucket against a 10 GB threshold before uploads. On startup and every 30 minutes it removes JetVideo cloud copies after Buffer confirms publication. Unconfirmed and local files are kept.
- Updated offline help and fixed a freeze when closing during processing.

**Upgrading from 2.0.0?** Save your work, stop WATCH, close JetVideo and back up JetVideo Data. Run Setup once in the same folder or extract the portable ZIP over the previous portable build. The update-x64.zip file is for the built-in updater only.

## System requirements

| PC | Splitting and Whisper Base | 1080p60 editing | Auto editing and Large v3 |
|---|---|---|---|
| Processor | 4 cores | 6 cores | 6–8 cores |
| Memory | 8 GB | 16 GB | 16 GB |
| Graphics | Integrated | Integrated | Integrated |

These are guidelines for Windows 10/11 x64 with WebView2. All three workflows can run on the CPU. For long projects with Large v3, 32 GB of RAM gives more headroom. For optional acceleration on a compatible NVIDIA GPU, install the latest driver and choose CUDA for transcription or NVENC for export in Setup.

Allow about 17 GiB of working space for 30 minutes of source video or 31 GiB for an hour. Source files, JetVideo and models need additional space. [Disk space calculator](https://go.jetvideo.workers.dev/#requirements).

## New in 2.0.0

- A redesigned desktop interface with three workspaces and searchable offline help in place of the Qwen chat.
- Guided editing with manual episode order, automatic opening and ending detection, full review copies, editable cuts, Windows notifications and a saved project.
- A portrait editor with presets, looping footage, backgrounds, music fades, linked episode labels and a 10-second preview. Export at 1080 × 1920, 60 fps.
- Local Whisper transcription, caption styling, SRT import/export and splitting to a chosen folder.
- Buffer channel selection, approval queue, scheduling, history and a separate release code for restarting part numbers.

## Installation

Windows 10 or 11 x64, WebView2 Runtime. **The application interface is in Russian.** Choose a writable folder. Setup and the portable ZIP include Whisper Base, Silero and FFmpeg. For the ZIP, extract all files and run JetVideo Next.exe.

Setup offers three independent downloads verified by SHA-256. Whisper Large v3 (3.1 GB) is the larger speech model. CUDA (736 MB) accelerates transcription. NVENC (119 MB) accelerates video encoding for montage and caption export. NVIDIA acceleration requires compatible hardware and drivers. The CPU path works without these options.

Install Next separately from 1.2.0. Profiles and settings in JetVideo Data are not imported automatically. Reconnect your accounts and avoid running WATCH twice for the same channel. The editor works locally. Online lookup, music checks and posting use external services.

[1.2.0](https://github.com/DaniloAdmin/JetVideo/releases/tag/v1.2.0) · [Changelog](CHANGELOG.md) · [Build](BUILD.md) · [GPLv3](LICENSE) · [Third-party components](THIRD_PARTY_NOTICES.md)
