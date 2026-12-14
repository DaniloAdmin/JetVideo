# JetVideo — Automatic Video Publisher

[English](README.md) · [Українська](README.uk.md) · [Русский](README.ru.md)

**JetVideo splits long videos into numbered clips, adds timed banners, and generates Russian or Ukrainian subtitles offline.** Send finished clips to a TikTok publishing queue through Buffer and Cloudflare R2.

## Download JetVideo 1.2.0 for Windows 10 and 11 (64-bit)

- **[Windows installer](https://github.com/DaniloAdmin/JetVideo/releases/download/v1.2.0/JetVideo-Setup.exe)**. Choose a writable folder. Select Qwen3.5-2B for local assistance, Whisper Large v3 for speech recognition or NVIDIA CUDA for faster transcription. Optional downloads require internet access.
- **[Lightweight ZIP](https://github.com/DaniloAdmin/JetVideo/releases/download/v1.2.0/JetVideo-1.2.0-Windows-x64.zip)**. Extract the entire archive and run JetVideo.exe. Includes Whisper Base.
- **Full portable 7z**. Save [part 1](https://github.com/DaniloAdmin/JetVideo/releases/download/v1.2.0/JetVideo-1.2.0-Windows-x64-Full.7z.001) and [part 2](https://github.com/DaniloAdmin/JetVideo/releases/download/v1.2.0/JetVideo-1.2.0-Windows-x64-Full.7z.002) together. Open .001 in 7-Zip, extract the archive and run JetVideo.exe. Includes Whisper Base, Small and Large v3.

All editions include FFmpeg, FFprobe and Silero. Before upgrading, close JetVideo and back up JetVideo Data and any external workspaces. [Release notes, source and checksums](https://github.com/DaniloAdmin/JetVideo/releases/tag/v1.2.0)

## What's new in 1.2.0

- Per-account activity log with optional caption, hashtag and time approval before sending to Buffer.
- Season folder processing with playback and review of uncertain matches.
- Interrupted task recovery, faster transcription and improved word timing after pauses.

Editing works without an account. TikTok scheduling requires your own Buffer account with a connected TikTok channel and a Cloudflare R2 bucket.

**Cloudflare R2 for TikTok publishing.** R2 Standard includes 10 GB of storage throughout the month and a monthly allowance of requests at no charge. To activate R2, add a supported bank card or another accepted payment method in Cloudflare. Cloudflare charges for storage or requests above the free limits. [R2 pricing](https://developers.cloudflare.com/r2/pricing/#free-tier) · [Cloudflare payment methods](https://developers.cloudflare.com/billing/get-started/create-billing-profile/)

<a name="quick-start"></a>
## Quick start

**Split a video.** Open **Video Editor** and click **Add videos**. Select **Split into parts**. For two-minute clips, use `00:02:00` and `Part {part}`. Choose an output folder and click **Start splitting**.

**Add subtitles.** Open **Video Editor → Subtitles** and select a video. Choose a language and click **Transcribe speech**, or click **Load SRT**. Use **Play** to check the result before exporting.

**Schedule your first post.** Create a [Buffer API key](docs/BUFFER_SETUP.md) and set up your [Cloudflare R2 bucket](docs/R2_SETUP.md). Save the credentials in **Publishing → Connections**, link your TikTok channel under **Accounts**, then click **Test connections**. Add one video under **Dashboard** and select **More actions → Preview**.

Click the **globe** in the top right to switch languages. JetVideo remembers your choice. Click **?** or press **F1** to open this guide. Use the drop-down at the top to jump to a section.

<a name="first-run"></a>
## First run on Windows

The JetVideo installer and ZIP build are for Windows. There is no mobile or macOS build.

1. Open **JetVideo.exe** and add a video in **Video Editor**.
2. Open **Publishing** to set up posting. Select **Yes** to create a workspace under `JetVideo Data`, or **No** to choose a different workspace.
3. Keep `JetVideo.portable` and `tools` beside the EXE so it finds its tools and stores this copy's settings separately.
4. To use your own folders for a publishing profile, open **Publishing** → **Schedule** → **ready / scheduled / posted folders**. Give each profile its own folders. Changing a path leaves existing videos in their current location.

<a name="split-videos"></a>
## Split videos

For a quick export, choose **No banners** and enable **Fast, at keyframes (approximate duration)**. JetVideo copies the video and audio without re-encoding. Each new clip starts at the next available keyframe, so lengths can vary. Clear the checkbox when you need exact cuts.

1. Click **Add videos**. To select files already in a profile's `ready` folder, use **⋯ → From Publishing** in the source video panel. Choose **Split into parts**.
2. Set **Part duration** and **Filename template**. Use seconds, `MM:SS` or `HH:MM:SS` for duration. For a series already in progress, change **Starting number**. `Part {part:03d}` creates `Part 001.mp4`, `Part 002.mp4` and so on. Numbering continues across source files in list order.
3. Choose **No banners**, **Overlay banners** or **Freeze-frame banners**. When using banners, click **Add banner**, pick a file and set its start time. `00:00:30` starts the banner 30 seconds into **each part**. An overlay keeps the clip's duration. A freeze-frame adds time to the clip.
4. Fast splitting always keeps the final short clip. In accurate mode, use **Keep the final short clip** to control whether it is saved. A banner scheduled outside that clip is skipped. Check **Log** for details.
5. Pick the output folder and click **Start splitting**. When done, click **Open folder** or **Send to Publishing** to copy the output into one or more profiles' `ready` folders. Start scheduling from **Publishing**.

<a name="episode-trim"></a>
## Remove an opening or ending

1. Drop a folder of episodes from one season into Video Editor and choose a separate output folder.
2. Select **Remove opening and ending** for automatic processing or **Review cuts** to inspect the boundaries first. For best results, include several episodes with the same themes.
3. Choose an episode and a section. Seek to the desired time and press Play. Click the video to pause or resume. Adjust the boundaries and select only sections to remove. Check uncertain repeats across all episodes before confirming.

JetVideo uses chapters, frame similarity and available timestamps. Lookups may send a title derived from the filename, series ID, episode number and duration to AniList and AniSkip. The video stays on your computer. Check the result manually when themes change.

<a name="subtitles"></a>
## Add subtitles to a whole video

1. Open **Video Editor → Subtitles** and click **Transcribe speech**. If there is no video selected, choose one when prompted and transcription will start. Finished subtitles appear in the phrase list. Click **Load SRT** to open existing subtitles.
2. Click **Play** to check the subtitles against the sound. Use the timeline or select an item under **Phrases** to jump to that moment. To correct the text, click **Apply edit** after making the change. To remove a phrase, select it in the list and press **Delete** or click **Delete phrase**.
3. To write a subtitle manually, click **Add phrase** under **Phrases**. The start defaults to the current playback position. Set the start and end using seconds (e.g. `12.5`) or a timecode (e.g. `01:12.5`), enter the text, and click **Save**. To move a selected phrase one row up or down, click **↑** or **↓**. Both phrases take the time range of their new row, and the selection follows the phrase you moved.
4. Drag the subtitles to position them. In **Appearance**, adjust the font, outline, background or active-word highlighting. Word highlighting is approximate with an SRT or when **Speech only** is enabled.
5. Use **Save SRT** under **Phrases** for a separate subtitle file or **Export MP4** to burn the subtitles into the picture. Use **Send to splitter** to open the exported video for the next cut.

**Speech only** is on by default. It skips audio without detected speech and removes standalone fillers such as “ах” and “ух” from automatic subtitles. Singing may still be detected as speech, and very quiet speech may be missed. Clear the checkbox to transcribe the full audio track. The bundled speech filter uses Silero. [Silero model for whisper.cpp](https://huggingface.co/ggml-org/whisper-vad/blob/main/ggml-silero-v5.1.2.bin)

This lightweight build uses Whisper Base and detects the language automatically. To set it yourself, choose Russian or Ukrainian in the settings menu. Long videos are processed in sections, and subtitle timecodes refer to the original video. Progress appears at the bottom of the window.

<a name="acceleration"></a>
## NVIDIA subtitle acceleration

For speech recognition, select NVIDIA CUDA in Setup. Accelerated MP4 export requires FFmpeg with NVENC. The included FFmpeg has no NVENC encoder. If you have a compatible build, put the full path to its ffmpeg.exe on one line in tools/subtitle-nvenc.txt in the application folder. With stock tools, export runs on the CPU.

Choose a transcription device in the gear menu. **Device · Auto** uses the optional NVIDIA CUDA component when installed. If unavailable, it retries the current section on the CPU and keeps completed sections. **NVIDIA CUDA** requires an NVIDIA GPU and stops on failure. **Processor (CPU)** uses the original engine. The progress line shows the device in use. Model selection, speech filtering and MP4 export are separate settings.

Choose **Export with NVIDIA** for accelerated export. The progress line shows **NVDEC + CUDA + NVENC** when the GPU, video format and FFmpeg build support hardware overlays. If CUDA fails, JetVideo retries the current section with standard overlays and NVENC encoding. If NVENC is unavailable, export starts on the CPU. Compatible AAC tracks are copied without re-encoding.

Click **Check spelling** to mark words in the selected or detected language. Right-click a marked word for suggested replacements. This works on automatic subtitles and imported SRT files. Replacing a word keeps the phrase's timecodes.

Automatic subtitles follow sentence boundaries and nearby pauses. The preview and export balance line widths and keep short linking words with the phrase that follows. Use Enter in the phrase editor to place a line break.

Automatic captions stay visible for up to 0.8 seconds after a line ends. If the next line starts earlier, it takes over at its start time. For existing subtitles, load the SRT and choose **Extend SRT display time** from the settings menu.

<a name="recovery"></a>
## Resume after a power outage

- Open **Video Editor → Subtitles**. JetVideo restores the latest draft, including phrases and styling. Keep the source video at its original path.
- Click **Resume transcription**. Whisper reuses completed blocks and repeats the unfinished block. Use the same model and transcription settings.
- Click **Resume MP4 export**. Long exports keep completed sections of about five minutes of video. Sections stay in `.jetvideo-export-recovery` next to the final MP4 until assembly finishes. Short exports restart using the saved draft.
- In the video splitter, click **Resume splitting**. Accurate splitting starts with the first unfinished part. Fast splitting may reread the interrupted source while keeping finished files and their numbering.

<a name="banners"></a>
## Add banners to whole videos

1. Choose **Whole video with banners** and add source videos. Click **Add banner** to select a video, PNG or JPEG.
2. Set the time from the beginning of the source, position, size, opacity and duration. The default duration for an image is three seconds. The layout preview uses a 9:16 frame. Percentages apply to the source video's actual dimensions.
3. Use **Settings** to adjust H.264 quality, fitting, chroma key and freeze-frame audio. Select an output folder and click **Create video**.

You can add up to 40 banners per video. **Overlay** supports banners that appear at the same time and keeps the original audio and duration. **Freeze-frame** pauses the source, extends the output and optionally plays the banner's audio. Use one mode for all banners in the same job. Leave at least one frame on both sides of a freeze-frame insertion.

**Save template** and **Load template** are in the **⋯** menu in **Banners**. A template stores paths to banner files. Check those paths when moving to another computer. **Cancel** stops encoding and keeps completed outputs. Use the editor's **Settings** menu to open the processing log. Exports preserve the source files and use a new name when the output name is already taken.

<a name="connections"></a>
## Connect Buffer and Cloudflare R2

Open **Publishing → Connections**. Click **?** next to a field to see where to find its value. Both setup guides include screenshots. [Buffer API key](docs/BUFFER_SETUP.md) · [Cloudflare R2 setup](docs/R2_SETUP.md)

Open **Publishing** → **Connections** and fill in these fields.

| Field | Where to find the value |
| --- | --- |
| Buffer API Key | Personal key in Buffer Settings → API |
| R2 Endpoint | Your R2 account's HTTPS S3 endpoint |
| R2 Access Key ID / Secret Access Key | S3 credentials for the selected bucket |
| R2 Bucket | Bucket name |
| R2 Public URL | Public HTTPS base URL for the bucket, without a filename |

Buffer must be able to fetch the video at its public URL. Enable public access or configure your own domain on R2. Give JetVideo read, write and delete access scoped to the selected bucket. **Test connections** queries Buffer, writes a small test object to R2, checks public access and removes the object.

Windows encrypts the saved workspace `.env` for the current user. JetVideo encrypts existing keys when you open Publishing. On another PC or Windows account, re-enter your keys under Connections. Keep the workspace and backups private. [Blank configuration example](.env.example).

<a name="accounts"></a>
## Profiles and TikTok channels

Open **Accounts**. Use **New account** to create a profile and **Link Buffer** → **Find in Buffer** to select and save a TikTok channel. Repeat for each channel. Profiles share Buffer and R2 connections and have separate queues, folders, schedules and history. Use **Archive / restore** to hide unused profiles. **Delete profile** removes the profile from JetVideo and leaves its files and Buffer posts in place.

JetVideo publishes to TikTok through a linked Buffer channel. JetVideo does not support YouTube or Instagram even if those channels are present in Buffer.

<a name="single-publication"></a>
## Publish one video

Select a connected Buffer channel. Demo mode sends nothing. Direct TikTok access requires separate configuration.

1. Open Publishing → Dashboard and click Publish to TikTok.
2. Select a video and channel. Review the caption and cover frame. Choose visibility and timing if available.
3. Verify the account before sending. Use Check status to see the result.

<a name="first-publication"></a>
## Schedule a post

1. Select a profile and open **Schedule**. Click **Time zone** and choose a city or region. You can search for `Kyiv`, `New York`, or `UTC`. Set publishing windows and a queue limit, then click **Save schedule**. JetVideo schedules one video per window at a random time within it.
2. Put a test video in the profile's `ready` folder or use **Add videos** on **Dashboard**. Wait until copying finishes and the file reaches the minimum age. By default this takes 15 seconds.
3. Set up a caption template and preview the result. [Captions and tags](#captions-and-tags)
4. Return to **Dashboard** and select **More actions → Preview**. After review, click **Fill queue** and confirm. For all active profiles, use **More actions → Fill queue · all accounts**. **Start WATCH** repeats this for the active profile at the configured interval while JetVideo is open.
5. Check the post in Buffer and TikTok. In **Posting history → More actions**, click **Check Buffer** to refresh its state. A video goes from `scheduled` to `posted` after Buffer reports `sent`.

<a name="approval"></a>
## Approve posts before sending

1. On the Dashboard, enable **Require approval before sending** before starting WATCH or filling the queue. This applies to all profiles. Posts already sent to Buffer keep their schedule.
2. Open **Activity log** and click a pending filename under the intended account. Check the video, date and time, caption and hashtags.
3. Save a draft to decide later or select **Approve and send** to submit the post to Buffer. Removing a pending file moves it to ready/removed.

<a name="watch"></a>
## Automatic posting and the ready folder

After connecting the services and linking a TikTok channel, select the profile in **Publishing**. Open **Dashboard → More actions → ready** and put your finished videos there. You can also drag videos onto the **Queue** card. Click **Start WATCH**. While JetVideo is open, it checks the folder and fills the Buffer queue according to the schedule. Posts already accepted by Buffer stay in its queue after JetVideo closes.

To withdraw a video before submission, select it in **Queue** and click **Remove** or press **Delete**. The log also shows **Remove** next to each video awaiting approval. The file moves to `ready/removed`, where you can move it back to `ready`.

Each profile has its own WATCH. Start or stop the selected profile on the Dashboard. Use **More actions** to control all accounts. If a music check stops one profile, the others keep running.

Open **… → Startup and recovery** for three independent options. All are off by default.

- **Start at Windows sign-in** opens JetVideo when you sign in to your Windows account.
- **Minimize to tray** keeps WATCH running when you click the close button. Click the icon by the clock to reopen the window. Choose **Quit JetVideo** to exit.
- **Resume WATCH after a crash** restarts previously running profiles on the next launch if channel assignments and approval settings still match. With approval off, videos can go straight to Buffer. Stopping WATCH manually or quitting through the menu keeps it off.

To resume an interrupted split, transcription or subtitle export, select the unfinished task in the same window. Keep the source video in its original location.

<a name="queue-cleanup"></a>
## Clear the scheduled folder

Open **Publishing → Dashboard → More actions**. Choose **Clear scheduled · selected profile** or **Clear scheduled · all profiles** and review the paths before confirming. This deletes the local top-level files. Buffer posts, JetVideo history, and subfolders are kept.

<a name="history"></a>
## Posting history and statuses

Open **Posting history** from **Dashboard** or the sidebar. Search by filename or part number. Double-click a row or select it and click **Details** to see the full filename, status, date and part number.

### Failed or uncertain posts

`uploaded` means the video reached R2. `scheduled` means Buffer accepted it into the queue. `sent` confirms publication. If the submission response is lost, the item is marked `uncertain`; the R2 copy and the submission record are kept, and automatic retries are blocked.

Stop WATCH and use **Posting history → More actions → Check Buffer** to compare the saved caption, channel and submission time against posts in Buffer. A single clear match restores the record. If there is no match, check both TikTok and Buffer yourself before using **Return to ready**. A missing post in Buffer can be outside its available history. Use a separate fill-queue action when you are ready to try scheduling again.

Keep `state.json` and its backups. The history protects against duplicate submissions using saved part/post IDs and SHA-256 hashes for videos handled by this version. If the history is damaged, stop WATCH and restore a known-good backup.

<a name="music-check"></a>
## Check music before submitting

### Create an ACRCloud access token

1. Sign up for ACRCloud and confirm your email address. File Scanning has a 14-day trial. Sign in to see current rates. [Sign up](https://console.acrcloud.com/signup) · [File Scanning pricing](https://console.acrcloud.com/filescanning#/pricing)
2. In the console, open **Developer Setting → Personal Access Token → Create Token**. Enter a name of your choice in **Name**. Under **Scopes**, select only **read-filescanning** and **write-filescanning** in the **filescanning** group. These permissions let JetVideo upload the audio, read the result and remove the temporary file. Click **Create** and copy the token. [ACRCloud developer settings](https://console.acrcloud.com/account#/developer)

### Create a File Scanning container

1. In the console's top menu, open **Products → File Scanning → Containers** and click **Create**. Enter a name of your choice in **Name**. [File Scanning containers](https://console.acrcloud.com/filescanning#/fs-containers)
2. Under **Audio Engine**, select **Audio Fingerprinting**. Set **Audio Source** to **Line-in Audio** and **Buckets** to **ACRCloud Music**.
3. Under **Scanning Policy**, select **Traverse Scanning** to check the entire clip. Set **Rec Length** to `10` and **Interval** to `0`. You can leave **Result Callback URL** blank. Click **Confirm**. [ACRCloud container settings](https://docs.acrcloud.com/reference/console-api/file-scanning)
4. Open the new container and note its numeric **Container ID** and region. Use `eu-west-1` for **Europe**.

### Check a video in JetVideo

1. Open **Publishing → Dashboard → More actions → Check music**. Paste the token into **ACRCloud API Token**, enter the number in **File Scanning Container ID** and select the **Container region**. The settings are saved to your local `.env` file when you start a check or click **Save**.
2. Place a test video in the selected profile's `ready` folder and click **Check ready**. The manual check processes every MP4, MOV and WebM file in that folder without submitting posts. JetVideo sends only the audio track to ACRCloud.
3. Open the **Activity log** to see each file's result. If the service recognizes music, the log shows the track and timestamps when available. **No matches found** means the check found no track in the catalog. **Check incomplete** means JetVideo couldn't get a result.
4. To check automatically, enable **Check before WATCH and submission** and save the settings. If a track is found or a check can't be completed, WATCH stops before uploading the batch to R2 or submitting it to Buffer. Review the log, address the flagged files or the reported error, then start WATCH again.

TikTok evaluates uploads separately. Check your rights to use the audio and video independently of the scan.

<a name="captions-and-tags"></a>
## Captions and tags

Open Publishing → Captions and tags. Add hashtags with # separated by spaces in the right field, for example `#video #clips`. Insert `{hashtags}` into the template on the left and click Save captions and tags.

Open **Publishing → Captions and tags** for the profile you want. Write the post caption on the left and the hashtag sets on the right.

### Caption templates

For a regular video, write a fixed caption or enter `{filename}` to use the filename without its extension. For a series of clips, use `{part}`. With `Part 7.mp4`, the template `Funny moment · Part {part}` produces “Funny moment · Part 7”.

Enter at least one template in **Caption templates**. If you want alternatives, put `---` on a line of its own between them. Here are two templates that include tags.

```text
Funny moment · Part {part}
{hashtags}
---
Highlights · Part {part}
{hashtags}
```

JetVideo recognises part numbers in names like `7.mp4`, `7_with_ad.mp4`, `Part 7.mp4`, `часть 7.mp4`, and `частина 7.mp4`. For other filenames, use `{filename}`. The `{season}` and `{episode}` variables insert the season and episode. Before using them, save the corresponding part ranges under **Seasons and episodes**. For example, assign parts 1 through 3 to season 1, episode 2.

### Hashtag sets

In **Hashtag sets**, prefix each tag with `#` and separate tags with spaces. Each line is one set. Put `{hashtags}` in the template where you want the tags to appear.

```text
#clips #funny
#video #highlights
```

If you enter multiple templates and sets, JetVideo picks one of each independently at random. Leave the right field empty to publish without tags.

Click **Caption preview** and enter a filename and a sample part number, such as `7`. If it looks right, click **Save captions and tags**. If you are setting up your first post, check that the services are connected. [Connect Buffer and Cloudflare R2](#connections)

<a name="models"></a>
## Whisper models and the Qwen assistant

The installer includes Whisper Base and offers optional Qwen3.5-2B, NVIDIA CUDA and Whisper Large v3 components. Large v3 appears as **Maximum accuracy** in the subtitle editor’s gear menu, where you can also choose Ukrainian or Russian. Open Qwen via **⋯ → JetVideo assistant** for writing and help. Use the Publishing tab to submit videos.

<a name="statistics"></a>
## Statistics and sync

Open **Statistics** and click **Refresh all**. Metrics come from Buffer. A dash indicates missing data, and an asterisk marks an incomplete total. [Buffer metrics documentation](https://developers.buffer.com/guides/post-metrics).

Go to **Sync** → **Check all accounts** to compare saved posts with Buffer. Review the results before using **Apply Buffer statuses**. To check one profile, use **Posting history → More actions → Check Buffer**.

<a name="workspace"></a>
## Data, logs and updates

Both the installer and the portable ZIP keep settings in `JetVideo Data` beside the EXE, with `data` as the default workspace. If you chose a workspace on another drive, its profiles and history are stored there. Processing and publishing have separate logs.

To update, stop WATCH, close JetVideo and back up your workspace and editor preferences. Extract the entire new ZIP with its `tools` folder. To reuse an existing workspace, choose it when opening **Publishing** for the first time or use **Activity log → Connect folder**. **Move to another drive** copies the workspace and keeps the original folder.

<a name="troubleshooting"></a>
## Troubleshooting

| Problem | What to check |
| --- | --- |
| No videos get picked up | File copy completed, minimum file age, profile history and matching SHA-256 |
| Buffer returns 401 or 403 | Personal API key permissions and TikTok channel connection |
| Buffer returns 429 | Service rate limits, queue and account plan |
| R2 upload works but the video URL fails | Public domain, direct HTTPS URL and bucket settings |
| Wrong publishing time | IANA time zone and configured windows |
| FFmpeg or FFprobe missing | Extract the full ZIP or select FFmpeg under **Settings** |
| Automatic subtitles unavailable | Extract the entire ZIP and keep `tools/whisper` beside the EXE |
| Banner missing from a short clip | Set a start time within that clip and check **Log** |
| Workspace unavailable | Reconnect the original drive or restore the workspace from backup |

## Header buttons

- **?** opens this guide. **F1** opens it from either main screen.
- The **globe** switches between English, Ukrainian and Russian.
- **⋯** opens the site, issue tracker, startup and recovery settings, assistant (with Qwen installed) and quit command.

## Development and license

The release uses CPython 3.12.14 x64 with Tkinter. `requirements-build.lock` contains the build dependencies. Run `python -m pytest -q` for tests or `build_windows.bat` to build the EXE and run its smoke test.

JetVideo 1.2.0 corresponds to the `v1.2.0` tag. Copyright © 2026 axegaoo. The JetVideo code is licensed under the GNU GPL, version 3 only (`GPL-3.0-only`). Keep the applicable notices when redistributing copies and make corresponding source available as required when distributing binaries. [License](LICENSE) · [Copyright](COPYRIGHT.md) · [Third-party notices](THIRD_PARTY_NOTICES.md)
