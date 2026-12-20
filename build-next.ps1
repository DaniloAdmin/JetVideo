param([string]$Python = "$PSScriptRoot\.venv\Scripts\python.exe")
$ErrorActionPreference='Stop'
Set-Location -LiteralPath $PSScriptRoot
# Some Python distributions load an extra trust file in SSLContext.__new__.
$sslData = @()
$trustFile = & $Python -c "import pathlib,ssl; ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT); print(pathlib.Path(ssl.__file__).with_name('codex-rejected-cas.pem'))"
if ($LASTEXITCODE -ne 0) { throw 'TLS initialization failed in build environment' }
if (Test-Path -LiteralPath $trustFile -PathType Leaf) {
    $sslData = @('--add-data', "$trustFile;.")
}
& $Python -m PyInstaller @sslData --noconfirm --windowed --onefile --name "JetVideo Next" --distpath . --add-data "source/web;web" --add-data "source/icon.ico;." --icon source/icon.ico --add-data "source/starter_config.json;." --add-data "source/locales;locales" --add-data "source/third_party;third_party" --collect-all spylls --collect-all tzdata --collect-data webview --hidden-import webview.platforms.edgechromium --hidden-import webview.platforms.winforms source\next_app.py
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
if (Test-Path -LiteralPath '.\tools\balls\00.mp4') {
    & $Python build_update.py
    exit $LASTEXITCODE
}
