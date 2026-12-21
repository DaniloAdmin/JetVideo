"""Offline episode highlights. All timestamps refer to the original media."""
import math
import re
import subprocess
import tempfile
from array import array
from pathlib import Path

import requests
from PIL import Image, ImageChops

import episode_trim
import subtitles
import film_scenes

RATE = 3
SIZE = (64, 36)
SAMPLES = 4000
JOKE = re.compile(r'\b(?:х[аи]х[аи]|ха[ -]ха|шут\w*|жарт\w*|смеш\w*|сміш\w*|прикол\w*|издеваешься|серьёзно|серьезно|сміх|смех)\b', re.I)
STORY = re.compile(r'\b(?:почему|навiщо|чому|никогда|ніколи|на самом деле|насправді|правд\w*|секрет\w*|тайн\w*|обман\w*|бреш\w*|уби\w*|вбив\w*|смерт\w*|умр\w*|згадай|вспомни\w*|призна\w*|невозможно|неможливо|понял\w*|зрозумів\w*)\b', re.I)


def identify(path, media):
    tags = {k.lower(): str(v).strip() for k, v in media['format'].get('tags', {}).items()}
    def number(*keys):
        for key in keys:
            if re.fullmatch(r'[0-9]{1,4}', tags.get(key, '')) and int(tags[key]):
                return int(tags[key])
    title = tags.get('show') or tags.get('series') or ''
    season = number('season_number', 'season')
    episode = number('episode_sort', 'episode_number', 'episode_id', 'episode')
    origin = 'Метаданные' if title or episode else ''
    for name, label in [(tags.get('title', ''), 'Метаданные'), (path.stem, 'Имя файла')]:
        clean = re.sub(r'\[[^\]]*\]', ' ', name).replace('_', ' ').replace('.', ' ').strip()
        match = episode_trim.EPISODE_NAME.match(' '.join(clean.split()))
        if match and int(match['episode']) > 0:
            if title and episode_trim._title_key(title) != episode_trim._title_key(match['title']):
                continue
            title = title or match['title'].strip()
            season = season or (int(match['season']) if match['season'] else None)
            episode = episode or int(match['episode'])
            origin = origin or label
            break
    return dict(title=title, episode=episode, season=season, origin=origin)


def lookup_episode(info):
    if not info['title'] or not info['episode'] or info['season']:
        return info
    try:
        response = requests.get('https://api.tvmaze.com/singlesearch/shows',
                                params={'q':info['title'], 'embed':'episodes'}, timeout=(4, 8))
        response.raise_for_status()
        show = response.json()
        if (show['type'] != 'Animation' or show['language'] != 'Japanese'
                or episode_trim._title_key(show['name']) != episode_trim._title_key(info['title'])):
            return info
        hits = [row for row in show['_embedded']['episodes'] if row['number'] == info['episode']]
        if len(hits) == 1 and hits[0]['season']:
            return dict(info, season=hits[0]['season'], episodeName=hits[0]['name'], origin='TVmaze')
    except (requests.RequestException, ValueError, KeyError, TypeError):
        pass
    return info


def identify_online(ff, path, duration, cancel):
    """User-requested lookup only. Require agreement between independent frames."""
    matches = {}
    for fraction in (.33, .58, .76):
        if cancel.is_set():
            raise ValueError('Поиск остановлен')
        frame = subprocess.run([ff, '-v', 'error', '-nostdin', '-ss', str(fraction * duration),
                                '-i', str(path), '-frames:v', '1', '-vf', 'scale=480:-2',
                                '-f', 'image2pipe', '-vcodec', 'mjpeg', '-'],
                               capture_output=True, timeout=15, creationflags=subprocess.CREATE_NO_WINDOW)
        if frame.returncode or not frame.stdout:
            continue
        response = requests.post('https://api.trace.moe/search?cutBorders=2', data=frame.stdout,
                                 headers={'Content-Type': 'image/jpeg'}, timeout=(5, 15), allow_redirects=False)
        response.raise_for_status()
        results = response.json().get('result') or []
        if not results:
            continue
        hit = results[0]
        episode = hit.get('episode')
        anime = hit.get('anilist')
        if hit.get('similarity', 0) < .90 or not isinstance(episode, int) or not isinstance(anime, int):
            continue
        pair = (anime, episode)
        matches[pair] = matches.get(pair, 0) + 1
        if matches[pair] == 2:
            if cancel.is_set():
                raise ValueError('Поиск остановлен')
            result = requests.post('https://graphql.anilist.co', timeout=(4, 10), json={
                'query': 'query($id:Int){Media(id:$id,type:ANIME){title{english romaji}}}',
                'variables': {'id': anime}})
            result.raise_for_status()
            names = result.json()['data']['Media']['title']
            title = names.get('english') or names['romaji']
            season = re.search(r'\b(?:Season\s+(\d+)|(\d+)(?:nd|rd|th|st) Season)\b', title, re.I)
            return dict(title=title, episode=episode, season=int(season[1] or season[2]) if season else None,
                        origin='Совпали два кадра · trace.moe')
    raise ValueError('Кадры не дали двух уверенных совпадений. Локальный подбор доступен.')


def signals(ff, path, duration, audio, cancel, notify):
    count = math.ceil(duration)
    motion, volume = [0.] * count, [0.] * count
    cuts, dark, black = [0.] * count, [0] * count, [False] * count
    pixels = math.prod(SIZE)
    with tempfile.TemporaryDirectory(prefix='jetvideo-moments-') as tmp:
        folder = Path(tmp)
        video = folder / 'frames.gray'
        sound = folder / 'sound.raw'
        args = [ff, '-v', 'error', '-nostdin', '-threads', '4', '-i', str(path),
                '-map', '0:v:0', '-vf', f'fps={RATE},scale={SIZE[0]}:{SIZE[1]}:flags=area',
                '-pix_fmt', 'gray', '-f', 'rawvideo', str(video)]
        if audio:
            args += ['-map', '0:a:0', '-ac', '1', '-ar', str(SAMPLES), '-f', 's16le', str(sound)]
        def progress(_):
            if video.exists():
                notify(f'Сравниваю кадры и звук · {min(98, int(100 * video.stat().st_size / pixels / RATE / duration))}%')
        if not subtitles._wait_process(args, folder, cancel, progress):
            raise ValueError('Поиск остановлен')
        with video.open('rb') as frames:
            prev = None
            for i in range(count * RATE):
                if cancel.is_set():
                    raise ValueError('Поиск остановлен')
                data = frames.read(pixels)
                if len(data) != pixels:
                    break
                frame = Image.frombytes('L', SIZE, data)
                tones = frame.histogram()
                second = i // RATE
                if sum(tones[:29]) > pixels*.77 and sum(tones[85:]) >= pixels*.009:
                    dark[second] += 1
                if sum(tones[:25]) > pixels*.985:
                    black[second] = True
                if prev:
                    hist = ImageChops.difference(prev, frame).histogram()
                    cuts[second] = max(cuts[second], sum(hist[26:])/pixels)
                    # Distinguish a moving shot from a single hard cut.
                    motion[i // RATE] += math.sqrt(sum(hist[15:]) / pixels) / RATE
                prev = frame
        if audio:
            with sound.open('rb') as stream:
                for i in range(count):
                    samples = array('h', stream.read(2 * SAMPLES))
                    if samples:
                        volume[i] = math.log1p(sum(s*s for s in samples) / len(samples))
    return motion, volume, cuts, [v>=2 for v in dark], black


def scale(values):
    ordered = sorted(values)
    lo, hi = ordered[len(values)//8], ordered[int(len(values)*.96)]
    return [min(1, max(0, (v-lo) / max(.001, hi-lo))) for v in values]


def speech_points(lines, count):
    speech, story, humor = ([0.] * count for _ in range(3))
    quotes = {}
    last_question = -100
    for i, (a, b, text) in enumerate(lines):
        if not (0 <= a < b and a < count):
            continue
        for j in range(int(a), min(count, math.ceil(b))):
            speech[j] = 1
        j = int(a)
        gap = (lines[i+1][0] if i+1 < len(lines) else count) - b
        question = '?' in text
        reply = a - last_question <= 12 and not question and len(text) <= 52
        pause = gap >= 2 and len(text) >= 7
        reveal = reply and pause
        story[j] += .9 * question + .6 * ('!' in text) + 1.3 * bool(STORY.search(text)) + .8 * pause + 2 * reveal
        if reveal and gap > 5:
            story[j] += 3
        humor[j] += 4 * bool(JOKE.search(text)) + .5 * question + .55 * reply + .6 * reveal
        if question:
            last_question = b
        if len(text) >= 7:
            quotes[j] = text
    return speech, story, humor, quotes


def bounds(center, length, lo, hi, volume, lines):
    start = max(lo, min(hi-length, center-length*.61))
    # Don't lead a dialogue with a long stretch of silence.
    nearby = [(a,b) for a,b,_ in lines if start <= a <= center]
    if nearby and nearby[0][0] > start + 7:
        start = nearby[0][0] - 3
    end = min(hi, start+length)
    if nearby and center+3 <= hi:
        last = max(b for a,b,_ in lines if start <= a < end)
        if end-last > 10 and last >= center-2:
            end = max(center+3, last+5)
    slack = min(7, length*.21)
    def snap(t, beginning):
        choices = [t]
        for a, b, _ in lines:
            x = a-.24 if beginning else b+.48
            if lo <= x <= hi and abs(x-t) <= slack:
                choices.append(x)
        choices.extend(i for i in range(max(math.ceil(lo), math.ceil(t-slack)), min(math.floor(hi), int(t+slack))+1))
        def cost(x):
            spoken = any(a-.08 < x < b+.08 for a, b, _ in lines)
            return 6 * spoken + abs(x-t)/slack + volume[min(int(x), len(volume)-1)] * .65
        options = [x for x in choices if (x <= center-2 if beginning else x >= center+2)]
        return round(min(options or [t], key=cost), 3)
    return snap(start, True), snap(end, False)


def recommend(motion, volume, lines, duration, excluded, length, *, scenes=None):
    count = len(motion)
    motion, volume = scale(motion), scale(volume)
    speech, story, humor, quotes = speech_points(lines, count)
    windows = []
    lo = 0
    for a, b in sorted(excluded) + [(duration, duration)]:
        if a-lo >= min(8, length):
            windows.append((lo, a))
        lo = max(lo, b)
    candidates = []
    for lo, hi in windows:
        for t in range(math.ceil(lo)+3, math.floor(hi)-2, 2):
            left, right = max(int(lo), t-6), min(int(hi), t+6)
            def avg(values):
                return sum(values[left:right])/(right-left)
            action = .65 * avg(motion) + .35 * avg(volume)
            dialogue = avg(speech)
            plot = min(1.4, sum(story[left:right])/7)
            comic = min(1, sum(humor[left:right])/5)
            # Downweight likely credits when a show has no chapter markings.
            edge = duration > 720 and (t < 86 or t > duration-90)
            weight = (.24 if dialogue < .35 else .72) if edge else 1
            if lines and not dialogue:
                weight *= .7
            scores = dict(action=action, story=plot*.65 + dialogue*.22 + action*.13,
                          humor=comic*.72 + dialogue*.2 + action*.08)
            scores['mix'] = max(action, scores['story'], scores['humor']*.86) + .09 * action
            candidates.append((scores, weight, t, lo, hi))
    groups = {}
    for mode in ('mix', 'action', 'story', 'humor'):
        clips = []
        if not lines and mode in ('story', 'humor'):
            continue
        for scores, weight, t, lo, hi in sorted(candidates, key=lambda c: -c[0][mode]*c[1]):
            if scores[mode] <= .01:
                continue
            if scenes and any(x['start']-4 <= t <= x['end']+4 for x in clips):
                continue
            if not scenes and any(abs(x['peak']-t)<length*1.4 for x in clips):
                continue
            if mode in ('story','humor') and not any((story if mode=='story' else humor)[max(0,t-6):t+6]):
                continue
            caution = False
            if scenes:
                a,b,caution = scenes.find(t,length,lo,hi)
            else:
                a, b = bounds(t, length, lo, hi, volume, lines)
            margin = 0 if scenes else 1
            if any(x['start'] < b+margin and x['end'] > a-margin for x in clips):
                continue
            focus = mode if mode != 'mix' else max(('action','story','humor'), key=scores.get)
            feature = humor if focus == 'humor' else story
            keys = [j for j in quotes if a <= j < b and abs(j-t) < 10]
            quote = quotes[max(keys, key=lambda j: feature[j] - abs(j-t)/25)] if keys else ''
            reason = {'action':'Движение и звук', 'story':'Реплики и паузы', 'humor':'Короткие ответы'}[focus]
            clips.append(dict(start=a, end=b, peak=t, reason=reason, quote=quote[:130], caution=caution))
            if len(clips) == (12 if scenes else 6):
                break
        if clips:
            groups[mode] = clips
    return groups


def analyze(features, data, cancel):
    key = data['id']
    path = features.source(key)
    media, duration = episode_trim._read_media(features.probe, path)
    if duration < 8:
        raise ValueError('Выбери видео длиной хотя бы 8 секунд.')
    info = identify(path, media)
    if data.get('catalog') is True and not data.get('online'):
        features.notify('Сверяю название с TVmaze')
        info = lookup_episode(info)
    if data.get('online') is True:
        features.notify('Сверяю кадры с trace.moe')
        return identify_online(features.ff, path, duration, cancel)
    film = data.get('film') is True
    length = int(data.get('length', 300 if film else 40))
    if length not in ((60,90,120,180,240,300) if film else (20,40,60,90)):
        raise ValueError('Выбери длительность момента')
    audio = next((s for s in media['streams'] if s['codec_type']=='audio'), None)
    excluded = episode_trim._chapter_intervals(media.get('chapters', []), duration)
    excluded.update(features.last.get(key, {}))
    if features.moment_cache.get('id') != key:
        features.moment_cache = {'id': key}
    cache = features.moment_cache
    if 'signals' not in cache:
        features.notify('Сравниваю кадры и звук')
        cache['signals'] = signals(features.ff, path, duration, audio is not None, cancel, features.notify)
    motion,volume,cuts,dark,black = cache['signals']
    chapters = media.get('chapters',[])
    if film:
        if data.get('scan'):
            return dict(duration=duration, rows=film_scenes.suggestions(media,duration,dark,black,cuts))
        excluded = film_scenes.removals(data.get('rows',[]),duration)
        info = dict(title=media['format'].get('tags',{}).get('title') or path.stem,origin='Фильм')
    lines = []
    note = 'Кадры и звук' if audio else 'Только кадры'
    if data.get('speech', True):
        draft = features.simple('draft', {'id': key})
        if draft.get('cues'):
            lines = sorted((x['start']/1000, x['end']/1000, x['text']) for x in draft['cues'])
            note = 'Черновик субтитров'
        elif audio:
            root = features.tools / 'whisper'
            model = next((root/f'ggml-{m}.bin' for m in ('base','small','large-v3')
                          if (root/f'ggml-{m}.bin').is_file()), None)
            if not model or not (root/'whisper-cli.exe').is_file():
                note = 'Кадры и звук · для анализа речи нужен Whisper или черновик субтитров'
            else:
                language = {'rus':'ru','ukr':'uk'}.get(audio.get('tags', {}).get('language'), 'auto')
                if 'lines' not in cache:
                    features.c.progress = 0
                    try:
                        cues = subtitles.transcribe(features.ff, path, root/'whisper-cli.exe', model, language,
                            cancel, features.notify, duration=duration, vad_model=root/subtitles.VAD_MODEL_NAME,
                            device='auto')
                        cache['lines'] = [(x.start/1000, x.end/1000, x.text) for x in cues or []]
                    except (ValueError, RuntimeError, OSError) as exc:
                        features.c.log(f'Моменты · анализ речи недоступен · {exc}')
                lines = cache.get('lines', [])
                note = f'Whisper · фраз {len(lines)}' if lines else 'Только кадры и звук · речь не распознана'
    if cancel.is_set():
        cache.pop('lines', None)
        raise ValueError('Поиск остановлен')
    features.source(key)
    scenes = None
    if film:
        features.notify('Ищу границы сцен')
        scenes = film_scenes.SceneBoundaries(scale(motion),scale(volume),lines,cuts,black,chapters,duration)
    groups = recommend(motion,volume,lines,duration,[(r.start,r.end) for r in excluded.values()],length,scenes=scenes)
    if not groups.get('mix'):
        raise ValueError('Подходящих моментов не найдено. Проверь исключённые фрагменты.')
    return dict(groups=groups, duration=duration, identity=info, note=note)

