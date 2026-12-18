# JetVideo Next

[English](README.md) · [Українська](README.uk.md) · [Русский](README.ru.md)

Edit episodes into vertical video, generate offline captions and schedule TikTok clips through Buffer and Cloudflare R2.

**[Download Setup · Windows x64](https://github.com/DaniloAdmin/JetVideo/releases/download/v2.0.0/JetVideo-Setup.exe)** · [Portable ZIP](https://github.com/DaniloAdmin/JetVideo/releases/download/v2.0.0/JetVideo-Next-2.0.0-Windows-x64.zip) · [SHA-256](https://github.com/DaniloAdmin/JetVideo/releases/download/v2.0.0/SHA256SUMS.txt)

## System requirements

| PC | Splitting and Whisper Base | 1080p60 editing | Auto editing and Large v3 |
|---|---|---|---|
| Processor | Ryzen 5 2600 / i5-8400 | Ryzen 5 5600 / i5-12400F | Ryzen 7 7700 / i5-14600KF |
| Memory | 8 GB | 16 GB | 32 GB |
| Graphics | Integrated | RTX 4060 / 3060 12 GB | RTX 4070 12 GB |
| Free SSD space | 20 GB | 50 GB | 100 GB |

Guidelines for Windows 10/11 x64 with WebView2. Allow extra space for source media and intermediate files on long projects. CPU processing is available and may take longer. Acceleration requires a compatible NVIDIA GPU, driver and the relevant Setup components. Allow 8–12 GB of VRAM for Large v3 with precise timing.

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
