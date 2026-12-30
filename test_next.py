from pathlib import Path
import sys
import runpy
sys.path.insert(0, str(Path(__file__).parent/'source'))
from next_features import guide
from next_core import Core
from app_info import resolve_subtitle_nvenc_ffmpeg


def test_new_help():
    for term, topic in [('баннер','banners'),('приглушение','banners'),('что нового','release-next'),
                        ('автомонтаж','auto-edit'),('стык','joins-next'),('NVENC','gpu-next'),
                        ('новый выпуск','new-series'),('установка','install-next'),
                        ('обновление','updates-next'),('обложка','covers'),
                        ('очистка R2','r2-clean'),('добавить Buffer','multi-next'),
                        ('производительность','pc-next')]:
        assert guide(term)[0][0]==topic


def test_optional_components(tmp_path):
    core = Core(tmp_path/'app')
    assert core.snapshot()['library']==[]
    cpu = tmp_path/'tools'/'ffmpeg.exe'
    assert resolve_subtitle_nvenc_ffmpeg(str(cpu)) == str(cpu)
    gpu = cpu.parent/'nvenc'/'ffmpeg-9.1-essentials_build'/'bin'/'ffmpeg.exe'
    gpu.parent.mkdir(parents=True)
    gpu.touch()
    assert Path(resolve_subtitle_nvenc_ffmpeg(str(cpu))) == gpu


def test_watch():
    runpy.run_path('check_watch.py')
