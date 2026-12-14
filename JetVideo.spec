import base64
from pathlib import Path

from PyInstaller.utils.hooks import collect_all
from PyInstaller.utils.win32 import versioninfo as vi
import runpy


version = runpy.run_path(str(Path(SPECPATH) / 'app_info.py'))['DISPLAY_VERSION']
numbers = (*map(int, version.split('.')), 0)
file_info = vi.VSVersionInfo(
    ffi=vi.FixedFileInfo(filevers=numbers, prodvers=numbers, flags=0, fileType=1),
    kids=[vi.StringFileInfo([vi.StringTable('040904B0', [
        vi.StringStruct(key, value) for key, value in {
            'CompanyName': 'JetPost', 'ProductName': 'JetVideo',
            'FileDescription': 'JetVideo | AutoPost', 'OriginalFilename': 'JetVideo.exe',
            'FileVersion': version, 'ProductVersion': version,
        }.items()
    ])]), vi.VarFileInfo([vi.VarStruct('Translation', [1033, 1200])])])


class JetVideoSplash(Splash):
    def generate_script(self):
        hooks = Path(SPECPATH) / 'build_hooks'
        motion = (hooks / 'launch_motion.tcl').read_text(encoding='utf-8')
        sprites = base64.b64encode((hooks / 'launch_motion.png').read_bytes()).decode('ascii')
        script = super().generate_script() + '\n' + motion.replace('@LOGO_SPRITES@', sprites)
        Path(self.script_name).write_text(script, encoding='utf-8')
        return script


td, tb, ti = collect_all('tzdata')
datas = [('starter_config.json', '.'), ('icon.ico', '.'), ('README.md', '.'),
         ('README.ru.md', '.'), ('README.uk.md', '.'), ('locales', 'locales'), ('docs', 'docs'),
         ('SECURITY.md', '.'), ('.env.example', '.'), ('LICENSE', '.'), ('COPYRIGHT.md', '.'),
         ('THIRD_PARTY_NOTICES.md', '.'), ('third_party', 'third_party')] + td
a = Analysis(['studio.py'], pathex=[], binaries=tb, datas=datas,
             hiddenimports=ti, hookspath=['build_hooks'], hooksconfig={},
             runtime_hooks=[], excludes=['pytest'], noarchive=False, optimize=0)
pyz = PYZ(a.pure)
splash = JetVideoSplash('launch_splash.png', a.binaries, a.datas, center='active', always_on_top=False)
exe = EXE(pyz, a.scripts, splash, splash.binaries, a.binaries, a.datas, [], name='JetVideo',
          debug=False, bootloader_ignore_signals=False, strip=False, upx=False,
          runtime_tmpdir=None, console=False, disable_windowed_traceback=False,
          icon='icon.ico', version=file_info)
