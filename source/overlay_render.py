from i18n import tr
from pathlib import Path
import base64
from dataclasses import replace
import os
import subprocess
import tempfile
from video_ad_inserter_core import PAD_TO_EVEN, prepare_insertions, probe_media, source_input_args


def _duck(windows, level):
    """One gain envelope for the union of audible intervals, in clip time."""
    if level == 1:
        return ''
    merged = []
    for start, end in sorted(windows):
        if merged and start <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], end)
        else:
            merged.append([start, end])
    # Evaluate every 5 ms, with short ramps inside the insert to avoid clicks.
    ramps = []
    for start, end in merged:
        fade = min(.035, (end - start) / 3)
        attack = f'(t-{start:.9f})/{fade:.9f}' if start else '1'
        ramps.append(f'clip(min({attack},({end:.9f}-t)/{fade:.9f}),0,1)')
    envelope = '+'.join(ramps)
    return f",asetnsamples=n=240:p=0,volume='1-{1-level:.6f}*({envelope})':eval=frame"


def _audio_maps(filters, opt, info, entries):
    if not opt.get('include_banner_audio'):
        return ['-map', '0:a?']
    gain = float(opt.get('banner_volume', 100)) / 100
    level = float(opt.get('original_volume', 20)) / 100
    if not 0 <= gain <= 1.5 or not 0 <= level <= 1:
        raise ValueError(tr('Проверь громкость баннера и основного видео.'))
    windows, tracks = [], []
    fmt = 'aresample=48000:async=1:first_pts=0,aformat=sample_fmts=fltp:channel_layouts=stereo'
    for i, entry in enumerate(entries, 1):
        if not gain or not entry.get('audio'):
            continue
        start = entry['time']
        length = min(entry['duration'], info.duration - start)
        if length < 1/48000:
            continue
        windows.append((start, start + length))
        fade = min(.008, length / 3)
        filters.append(
            f'[{i}:a:0]{fmt},atrim=duration={length:.9f},asetpts=PTS-STARTPTS,'
            f'volume={gain},afade=t=in:d={fade:.9f},afade=t=out:st={length-fade:.9f}:d={fade:.9f},'
            f'adelay={round(start*48000)}S:all=1[ad{i}]')
        tracks.append(f'[ad{i}]')
    if not tracks:
        return ['-map', '0:a?']

    # Keep each original language track separate. A silent source gets one new track.
    count = max(1, info.audio_tracks)
    ad_mix = ''.join(tracks)
    if len(tracks) > 1:
        ad_mix += f'amix=inputs={len(tracks)}:normalize=0,'
    ad_mix += f'apad=whole_dur={info.duration:.9f}'
    if count > 1:
        ad_mix += f',asplit={count}'
    filters.append(ad_mix + ''.join(f'[ads{i}]' for i in range(count)))
    maps = []
    for i in range(count):
        mix = f'[ads{i}]'
        if info.has_audio:
            filters.append(f'[0:a:{i}]{fmt}{_duck(windows, level)}[main{i}]')
            mix = f'[main{i}]{mix}amix=inputs=2:normalize=0,'
        filters.append(mix + f'alimiter=limit=0.95:level=0:latency=1,atrim=duration={info.duration:.9f}[mix{i}]')
        maps += ['-map', f'[mix{i}]']
    return maps + ['-b:a', '192k']


def preview_mix(source, opt):
    """Short in-memory audition of one insert and the first original track."""
    entry, = prepare_insertions(opt['insertions'])
    info = probe_media(opt['ffprobe'], str(source))
    if not probe_media(opt['ffprobe'], entry['banner']).has_audio:
        raise ValueError(tr('В баннере нет звуковой дорожки.'))
    if entry['time'] >= info.duration:
        raise ValueError(tr('Начало баннера за пределами ролика.'))
    offset = max(0, entry['time'] - .75)
    entry.update(time=entry['time'] - offset, audio=True)
    duration = min(12, info.duration - offset, entry['time'] + entry['duration'] + .75)
    filters = []
    maps = _audio_maps(filters, opt, replace(info, duration=duration, audio_tracks=1), [entry])
    args = [opt['ffmpeg'], '-nostdin', '-v', 'error', '-ss', str(offset), '-t', str(duration),
            '-i', str(source), '-stream_loop', '-1', '-i', entry['banner'],
            '-filter_complex', ';'.join(filters), *maps, '-ar', '24000', '-f', 'flac', 'pipe:1']
    try:
        data = subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=20,
                              creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)
    except subprocess.TimeoutExpired:
        raise ValueError(tr('Подготовка звука заняла слишком много времени. Проверь исходники.'))
    if data.returncode or not data.stdout:
        raise ValueError(tr('Не удалось подготовить звук. Проверь файл баннера и исходный ролик.'))
    return base64.b64encode(data.stdout).decode('ascii')


def render_overlay(owner, opt, source, target, info, entries, index, total):
    args = [opt['ffmpeg'], '-hide_banner', '-nostdin', '-y'] + source_input_args(source, opt)
    for entry in entries:
        args += ['-loop', '1'] if Path(entry['banner']).suffix.lower() in ('.png', '.jpg', '.jpeg') else ['-stream_loop', '-1']
        if entry['mode'] == 'Прозрачный WebM (alpha)' and entry.get('codec') in ('vp8', 'vp9'):
            args += ['-c:v', 'libvpx-vp9' if entry['codec'] == 'vp9' else 'libvpx']
        args += ['-i', entry['banner']]
    filters = ['[0:v]setpts=PTS-STARTPTS,setsar=1[base0]']
    for i, entry in enumerate(entries):
        w = max(2, int(info.width * entry['width'] / 100) // 2 * 2)
        h = max(2, int(info.height * entry['height'] / 100) // 2 * 2)
        x, y = info.width * entry['x'] / 100, info.height * entry['y'] / 100
        start, duration = entry['time'], entry['duration']
        effects = 'format=rgba'
        if entry['mode'] == 'Синий фон MP4 (удалить фон)':
            effects += f",colorkey={opt['key_color']}:{opt['key_similarity']}:{opt['key_blend']}"
        effects += (f',scale={w}:{h}:force_original_aspect_ratio=decrease,'
                    f'pad={w}:{h}:(ow-iw)/2:(oh-ih)/2:color=black@0,'
                    f'colorchannelmixer=aa={entry["opacity"]},fps={info.fps},'
                    f'trim=duration={duration},setpts=PTS-STARTPTS+{start}/TB')
        filters.append(f'[{i+1}:v]{effects}[banner{i}]')
        filters.append(f"[base{i}][banner{i}]overlay={x}:{y}:eof_action=pass:repeatlast=0:"
                       f"enable='between(t,{start},{start+duration})'[base{i+1}]")
    filters.append(f'[base{len(entries)}]{PAD_TO_EVEN}[vout]')
    audio = _audio_maps(filters, opt, info, entries)
    args += ['-filter_complex_threads', '1', '-filter_complex', ';'.join(filters), '-map', '[vout]',
             *audio, '-t', str(info.duration), '-c:v', 'libx264', '-preset', opt.get('x264_preset', 'medium'),
             '-crf', str(opt['crf']), '-pix_fmt', 'yuv420p', '-c:a', 'aac',
             '-movflags', '+faststart', '-progress', 'pipe:1', '-nostats', '-loglevel', 'error', '-f', 'mp4', target]
    with tempfile.TemporaryFile(mode='w+', encoding='utf-8') as errors:
        with subprocess.Popen(args, stdout=subprocess.PIPE, stderr=errors, text=True,
                              encoding='utf-8', errors='replace',
                              creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0) as proc:
            owner._monitor_cancel(proc)
            for line in proc.stdout:
                if line.startswith('out_time_ms='):
                    try:
                        progress = min(99, int(int(line.split('=')[1]) / 1e6 / info.duration * 100))
                        owner.events.put(('status', tr('Наложение {0}/{1}: {2}%').format(index, total, progress)))
                        owner.events.put(('progress', (index-1)*100 + progress))
                    except ValueError:
                        pass
            code = proc.wait()
        errors.seek(0)
        detail = errors.read()[-2500:]
    if code or not Path(target).exists() or Path(target).stat().st_size < 1024:
        Path(target).unlink(missing_ok=True)
        raise RuntimeError(detail or tr('FFmpeg завершился с кодом {0}').format(code))
