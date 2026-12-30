# Build JetVideo Next on Windows x64

Use Python 3.12 x64, PowerShell, WebView2 and Inno Setup 6.6 or newer with the Russian and Ukrainian translations installed. The checked-in HTML, CSS and JS run directly in WebView2.

1. In a clean checkout run the following commands.

~~~powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-next.txt
.\prepare-tools.ps1
.\build-next.ps1
& 'C:\Program Files (x86)\Inno Setup 6\ISCC.exe' installer.iss
~~~

2. Output files are JetVideo Next.exe and dist/JetVideo-Setup.exe. For a portable build keep the tools and third_party folders alongside the executable, license and notices. Never include JetVideo Data, test folders, secrets or local encoder paths.
3. Run check_banner_audio.py, check_auto_edit.py, check_montage.py, check_features.py, check_season.py, check_watch.py and check_workspace.py with the virtual environment's Python from the repository root. Use only isolated test accounts and temporary directories.

The runtime script copies the 15 bundled animations from loops/ and verifies the pinned v1.2.0 portable archive and extracts only the unchanged tools. It does not install the previous app. For an offline build copy the tools directory from the current portable release instead. Optional NVIDIA and Large v3 downloads are pinned in installer.iss. Source bundles for the bundled media tools and Python dependencies are in the [2.0.0 release](https://github.com/DaniloAdmin/JetVideo/releases/tag/v2.0.0).

## In-app updates

The footer version button checks GitHub Releases. Installed and portable Windows builds check automatically at startup and every 12 hours. A user must choose to download and then confirm restart. Save work and stop WATCH before installing. Closing instead of restarting discards the staged package. JetVideo 2.0.0 needs a one-time manual upgrade to a build with this feature.

For a stable release, set DISPLAY_VERSION in source/app_info.py and AppVersion in installer.iss to the same X.Y.Z value before building. Run check_update.py. Build both the full setup and portable package as usual. build-next.ps1 also runs build_update.py when bundled loops are available. Attach dist/JetVideo-Next-X.Y.Z-update-x64.zip unchanged to the public GitHub release tagged vX.Y.Z before marking it latest. Verify the asset has a GitHub sha256 digest. Never publish a dev bundle as a stable release.

The update archive contains only JetVideo Next.exe and tools/balls/NN.mp4. Settings, account data, models, optional GPU runtimes and Windows installer registration are untouched. If the release needs new external dependencies, omit the update archive to send users to the full installer. SHA-256 from GitHub verifies the transfer but does not independently authenticate the publisher. A failed file replacement triggers rollback. Test each release on a disposable copy.
