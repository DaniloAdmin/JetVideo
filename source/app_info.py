from pathlib import Path
import os
import shutil
import sys


APP_NAME = 'JetVideo Next'
PRODUCT_NAME = 'JetVideo'
PROJECT_NAME = 'JetVideo — Automatic Video Publisher'
EXE_NAME = 'JetVideo Next.exe'
INSTALL_MARKER = 'JetVideo.installed'
SITE_URL = 'https://go.jetvideo.workers.dev/'
ISSUES_URL = 'https://github.com/DaniloAdmin/JetVideo/issues'
DISPLAY_VERSION = '2.1.0'
VERSION = DISPLAY_VERSION
RELEASE_TAG = f'v{VERSION}'


def application_folder() -> Path:
    if getattr(sys, 'frozen', False):
        return Path(sys.executable).resolve().parent
    source = Path(__file__).resolve().parent
    return source.parent if (source.parent / 'JetVideo.portable').is_file() else source


def portable_home() -> Path | None:
    folder = application_folder()
    if (folder / 'JetVideo.portable').is_file() or (folder / INSTALL_MARKER).is_file():
        return folder / 'JetVideo Data'
    return None


def resolve_video_tools(preferred: str = '') -> tuple[str, str] | None:
    root = Path(getattr(sys, '_MEIPASS', Path(__file__).resolve().parent)).resolve()
    application = application_folder()
    suffix = '.exe' if os.name == 'nt' else ''
    name = 'ffmpeg' + suffix

    def paired(candidate):
        if not candidate.is_file():
            return None
        probe = candidate.with_name('ffprobe' + suffix)
        if probe.is_file():
            return str(candidate.resolve()), str(probe.resolve())
        return None

    if preferred.strip():
        return paired(Path(preferred.strip().strip('"')).expanduser())
    for directory in (application / 'tools', application, root / 'tools', root):
        if tools := paired(directory / name):
            return tools
    executable = shutil.which(name)
    return paired(Path(executable)) if executable else None


def resolve_subtitle_nvenc_ffmpeg(default: str) -> str:
    tools = Path(default).resolve().parent
    for path in (tools / 'nvenc' / 'ffmpeg-9.1-essentials_build' / 'bin' / 'ffmpeg.exe',
                 tools / 'nvenc' / 'bin' / 'ffmpeg.exe'):
        if path.is_file():
            return str(path)
    try:
        value = (tools / 'subtitle-nvenc.txt').read_text('utf-8-sig').strip().strip('"')
        candidate = tools.parent / value
        if value and candidate.is_file():
            return str(candidate.resolve())
    except (OSError, UnicodeError, ValueError):
        pass
    return default
