"""Native operations for the WebView2 workspace. File ids come from the native picker."""
from dataclasses import asdict
from datetime import datetime,timezone
from pathlib import Path
import re, json, uuid, os, threading, math
import subtitles as sub
import subtitle_spelling
import episode_trim as trim
from season_workflow import analyse_season,SeasonEpisode
from season_matching import SeasonCache
from video_ad_inserter_core import probe_media
from video_splitter import available_path, _write_plain
from media_files import commit_new_file
from profiles import _save
from music_check import MusicScanner,validate_music_credentials
import bot, credential_store, tiktok_buffer as tb, portfolio, insights
from tiktok_auth import TikTokDesktopAuth
from tiktok_direct import TikTokClient, PostOptions
from help_search import HelpTopic,find_topics,setup_topic,FEATURE_ROUTES

HELP=[
('release-next','Что нового в JetVideo Next 2.0.1','editor','Нажми на версию внизу справа, чтобы проверить обновления. Значок процессора открывает диагностику ПК. В автомонтаже можно собрать луп из 15 встроенных фрагментов. В публикациях доступны несколько подключений Buffer, обложки по аккаунтам, проверка объёма R2 и очистка облачных копий.'),
('updates-next','Как обновить JetVideo','editor','JetVideo проверяет стабильные выпуски на GitHub при запуске и каждые 12 часов. Для ручной проверки нажми на номер версии внизу справа. Выбери «Скачать обновление». Сохрани проект, останови WATCH, дождись завершения задач и нажми «Установить и перезапустить». «Позже» откладывает установку до следующего нажатия на версию. Если выйти до установки, пакет нужно загрузить заново. Папка JetVideo Data и модели не заменяются. Для перехода с 2.0.0 один раз установи Setup в ту же папку или распакуй портативную сборку поверх старой после закрытия приложения.'),
('pc-next','Проверка производительности ПК','editor','Нажми значок процессора вверху окна. Проверка обрабатывает тестовый фрагмент и предлагает параметры для твоего ПК. Перед автомонтажом сравни оценку времени и места со свободным объёмом диска. Фактическое время зависит от исходника и нагрузки.'),
('r2-clean','Объём и очистка Cloudflare R2','connections','В «Подключениях» нажми «Проверить объём бакета». JetVideo ограничивает загрузки порогом 10 ГБ. «Очистить опубликованные видео» показывает предварительный расчёт. Автоматическая проверка идёт при запуске и каждые 30 минут работы. Удаляются только облачные копии JetVideo с подтверждением публикации от Buffer. Если статус неизвестен, файл остаётся в R2. Локальные видео не удаляются.'),
('multi-next','Несколько подключений Buffer','connections','В «Подключениях» нажми «Добавить Buffer», задай имя и ключ. В параметрах аккаунта выбери нужное подключение, подставь канал из Buffer и сохрани. Проверь выбранный аккаунт. Общий WATCH обрабатывает профили из разных подключений.'),
('install-next','Установка и дополнительные компоненты','editor','Запусти JetVideo-Setup.exe и выбери папку, доступную для записи. Whisper Base входит в комплект. При необходимости отметь Large v3 для распознавания, CUDA для ускорения распознавания и NVENC для экспорта. Компоненты независимы. Для их загрузки нужен интернет. Позже можно снова открыть Setup и выбрать ту же папку. Сохраняй исходники и JetVideo Data отдельно перед переносом или удалением программы.'),
('gpu-next','NVENC для монтажа и субтитров','editor','Установи компонент NVENC и актуальный драйвер совместимой видеокарты NVIDIA. Видеоредактор и автомонтаж проверяют доступность кодировщика при запуске экспорта. В «Субтитрах» включи NVENC перед наложением. При недоступности кодировщика используется процессор. CUDA в списке устройств ускоряет распознавание речи отдельно. Быстрая нарезка по ключевым кадрам копирует видео без перекодирования.'),
('joins-next','Как проверить стыки и исправить вырезку','editor','После сигнала выбери серию. Оранжевые участки на шкале отмечают удалённые интервалы исходника. «Стык» запускает просмотр за четыре секунды до перехода. Если вырезано лишнее, нажми «Изменить вырезку», сними отметку или выставь начало и конец по кадру. Нажми «Применить границы». Кнопка «Проверить заново» повторяет поиск для выбранной серии. Если границы не найдены, в проекте останется целая серия.'),
('balls-next','Луп с шариками · случайный порядок','editor','На шаге «Оформление» нажми «Сгенерировать» рядом с лупом. В видеоредакторе кнопка называется «Сгенерировать луп». Программа перемешивает 15 фрагментов по 12 секунд без звука на всю длину проекта. При переходе между сериями луп продолжается. Кнопка «Перемешать» меняет порядок. Чтобы вернуть своё видео, выбери файл в строке лупа.'),
('style-next','Проба перед полным монтажом','editor','После проверки склеек выбери пресет и картинку фона. Для лупа выбери видео или нажми «Сгенерировать». Введи заголовок, укажи сезон и серию напротив каждого файла. В нижнем тексте оставь {season} и {episode} для автоматической замены. Нажми «Создать пробу». После изменения оформления повтори пробу. Выбери «Смонтировать» и дождись сигнала. Для исправлений нажми «Изменить монтаж».'),
('finish-next','Экспорт, уведомления и сохранение проекта','editor','Проверь ролик и перейди к субтитрам. Можно отдельно распознать и поправить фразы или сразу выбрать «Распознать и наложить». Полный MP4 останется в JetVideo Data/Экспорт. Нажми «Экспорт и нарезка», задай папку, длину и первый номер. Для точной длины отключи быструю нарезку. Если нет сигнала, проверь звук и уведомления Windows. После перезапуска открой «Автомонтаж» и продолжи последний проект. Поиск в новом проекте заменяет предыдущий черновик.'),
('new-series','Новый выпуск и повторная нумерация','home','Если части нового сезона снова начинаются с единицы, выдели их в очереди и нажми «Новый выпуск». Введи уникальный код выпуска. Номера сохранятся, а код в подписи поможет отличить новые части от прошлых публикаций.'),
('auto-edit','Автомонтаж нескольких серий','editor','В «Нарезке» нажми «Автомонтаж». Добавь серии, расставь их стрелками и запусти поиск заставок. «Стык» покажет переход, «Изменить вырезку» откроет исходник. Проверь все серии. Выбери пресет, фон, луп и подписи, создай пробу и запусти монтаж. На следующем шаге выбери язык, модель и оформление субтитров. Нажми «Распознать и наложить» или проверь фразы перед наложением. Полный файл останется в папке «Экспорт». Для частей укажи папку и длину. Команда «Продолжить сохранённый проект» открывает последний сохранённый этап.'),
('first-publication','Как выложить видео в TikTok','home','Подключи TikTok в Buffer. В «Аккаунтах» укажи канал и организацию, затем заполни «Подключения». Добавь MP4, MOV или WebM на главной, проверь план и нажми «Заполнить очередь». Если включено одобрение, открой ролик в очереди, проверь время и нажми «Одобрить и отправить».'),
('watch','Как автоматически публиковать из папки ready','home','Настрой окна расписания и подписи. На главной открой папку кнопкой с иконкой папки и добавь ролики. Включи WATCH. При включённом одобрении появятся черновики. Для автоматической отправки отключи одобрение осознанно. После закрытия программы наблюдение останавливается.'),
('covers','Обложки для TikTok','covers','Выбери аккаунт → Обложки. Задай кадр или добавь картинку. В режиме с текстом {part} берётся из 37.mp4 или JoJo__37.mp4, {season} и {episode} из диапазонов «Сезоны и серии». Картинка видна в начале или конце копии для Buffer. Кнопка «Сохранить» применяет настройки к следующим загрузкам этого аккаунта.'),
('accounts','Аккаунты и профили','accounts','Создай профиль и выбери его в боковом меню. В «Подключениях» добавь ключи Buffer. В параметрах аккаунта выбери Buffer и подставь канал. Общий WATCH работает со всеми подключениями. Перед загрузкой JetVideo проверяет объём общего бакета R2 и останавливает загрузку при превышении 10 ГБ. Канал и организация должны соответствовать данным Buffer. У каждого профиля своя очередь и расписание.'),
('buffer-api','Где взять ключ Buffer','connections','Войди в Buffer и подключи TikTok в Channels. В разделе разработчика Buffer создай API Key, скопируй в BUFFER API KEY. Сохрани вместе с параметрами R2 и проверь подключение. Никому не отправляй ключи.'),
('r2-bucket','Cloudflare R2 и бакет','connections','В dash.cloudflare.com открой R2 Object Storage. Создай отдельный bucket для видео, введи его имя в R2 BUCKET NAME. Затем создай ключи и настрой публичную ссылку. JetVideo сверяет публикации с Buffer при запуске, каждые 30 минут и при нехватке места. В «Подключениях» нажми «Очистить опубликованные видео», чтобы увидеть количество и объём копий до удаления. Для прежних версий проверяются соседние папки JetVideo Modern и JetVideo TikTok Preview.'),
('r2-credentials','Где взять ключи R2 и Endpoint','connections','В R2 открой управление API Tokens, создай токен с Object Read & Write для выбранного бакета. Перенеси Access Key ID и Secret Access Key в одноимённые поля. В ENDPOINT укажи адрес S3 API аккаунта без имени бакета.'),
('r2-public-url','Публичная ссылка R2','connections','В настройках бакета подключи публичный домен или включи публичный адрес r2.dev для тестов. В R2 PUBLIC BASE URL введи HTTPS-адрес без имени файла. По этой ссылке Buffer скачивает ролик. Храни здесь только материалы для публикации.'),
('billing','Почему Cloudflare просит карту','connections','Платёжная карта относится к аккаунту Cloudflare. Проверяй условия подключения в панели Cloudflare. JetVideo не принимает данные карты, вводить их в программу не нужно.'),
('captions-and-tags','Как добавить описание и хештеги','captions','Впиши описание в шаблон. Вставь {hashtags} там, где появятся теги. Запиши наборы через пробел, каждый набор с новой строки. Для вариантов описания используй разделитель --- на отдельной строке. Сохрани изменения.'),
('schedule','Как изменить расписание','calendar','Открой «Окна и автоматизация». Задай часовой пояс и ежедневные интервалы. Для одного черновика перетащи его в календаре на нужный день и сохрани время. Уже отправленные посты меняются в Buffer.'),
('montage','Видеоредактор • серия, луп и фон','montage','Перетащи серии, луп и картинку в редактор. Для лупа используй имя с «loop», «луп», «Физические игры» или «Ring Escape», либо брось видео на строку «Луп». Кнопка «Сменить серии» оставит оформление. В окне «Заставки» нажми «В монтаж», чтобы пропустить отмеченные интервалы. Вкладка «Слои» позволяет менять порядок, видимость и звук. Выбери серию на шкале и укажи номера. Пробел запускает просмотр, стрелки шагают по кадрам, Ctrl+B делит клип, Delete убирает выбранный материал, Ctrl+Z отменяет правку. Значок закладки сохраняет один пресет без серий. Исходники должны оставаться на месте. После остановки экспорта повтори его с теми же настройками, чтобы использовать готовые фрагменты.'),
('split-videos','Как нарезать видео','editor','Добавь видео или папку, введи длину части в секундах или ЧЧ:ММ:СС. Быстрый режим режет по ключевым кадрам, точный перекодирует. После нарезки выбери части для очереди.'),
('banners','Как добавить баннер','editor','В панели «Баннеры» выбери изображение или видео. Укажи время появления, размер, положение и длительность. Выбери наложение или стоп-кадр. Применённые вставки повторяются в каждой подходящей части.'),
('subtitles','Как сделать субтитры Whisper и SRT','editor','Выбери ролик и открой «Субтитры». Импортируй SRT или выбери модель и запусти распознавание. Исправь текст и тайминги, выбери стиль. Сохрани SRT или создай видео с субтитрами. Для продолжения открой тот же исходник.'),
('intro','Как убрать опенинг, эндинг и повторы','editor','Добавь серию или папку сезона. Открой «Заставки». В режиме «Только на компьютере» запросов к каталогам нет. Для одиночного файла можно включить сравнение с соседними сериями в той же папке. Если AniList не узнаёт название, введи числовой ID сериала из MyAnimeList. Номер серии читается из имени файла, например «Сериал - 01.mp4». Просмотри найденные интервалы, поправь границы в секундах и отметь только фрагменты для удаления. Новые файлы сохраняются в «Экспорт».'),
('music-check','Проверка музыки ACRCloud','connections','В ACRCloud создай контейнер File Scanning, Audio Fingerprinting, Line-in Audio, базу музыки и Traverse Scanning. В Developer Setting создай Personal Access Token для File Scanning. Введи регион, токен и ID контейнера в настройках ACRCloud. Проверка передаёт звуковую дорожку в сервис.'),
('single-publication','Как отправить один ролик вручную','home','Открой разовую публикацию на главной. Выбери файл вне ready, чтобы WATCH не отправил дубль. Проверь аккаунт, обложку и описание. Расписание доступно через Buffer. Для прямой отправки нужен настроенный TikTok Sandbox и сервер авторизации.'),
('folders','Как поменять папки аккаунта','accounts','В выбранном аккаунте открой «Папки». Назначь три отдельные папки для очереди, запланированных и опубликованных видео. Старые файлы останутся на месте. Перед заменой дождись завершения отправки.'),
('background','Как свернуть в трей и включить автозапуск','home','В меню «Ещё» открой «Фоновая работа». Включи нужные параметры и сохрани. Для восстановления WATCH после отключения питания включи автозапуск и возобновление. Компьютер должен работать, а пользователь должен войти в Windows.'),
('sync','Сверка очереди с Buffer','sync','Нажми «Сравнить записи», чтобы увидеть отличия. Кнопка синхронизации обновляет статусы и применяет правила очистки R2. Возвращай части в ready только после проверки, что поста больше нет в Buffer.'),
('history','История публикаций и статистика','history','В истории нажми на ролик, чтобы увидеть подпись и идентификатор поста. В статистике запроси данные из Buffer. Возможность просмотра показателей зависит от подключённого канала.'),
('episodes','Сезоны и серии','episodes','Задай диапазон номеров частей и укажи сезон и серию. Диапазоны не должны пересекаться. В шаблоне подписи используй {season}, {episode} и {part}.'),
('models','Какую модель Whisper выбрать','editor','Base быстрее, Small подходит для повседневной работы. Large v3 требует больше ресурсов. Выбери язык речи и устройство в разделе «Субтитры». CUDA ускоряет распознавание на совместимых видеокартах NVIDIA. NVENC используется отдельно при создании видео.'),
('approval','Как одобрить или убрать видео','home','Включи «Одобрять перед отправкой» до запуска WATCH. Нажми на ролик, проверь время и подпись. Можно сохранить правки или отправить в Buffer. Кнопка «Убрать» перемещает файл в removed.'),
('recovery','Восстановление после отключения света','editor','Открой исходник заново. Для незавершённой нарезки нажми «Продолжить нарезку». Для Whisper запусти распознавание с теми же параметрами. Черновик привязан к конкретному файлу. Для продолжения длительного экспорта выбери те же настройки.'),
]
def guide(q):
    topics=[HelpTopic(Path('Next'),i,t,k,body) for i,(k,t,page,body) in enumerate(HELP)]
    q=q.lower().strip()
    if not q:return HELP
    intent=setup_topic(q,'')
    special=[("updates-next","обнов|update|новая версия"),("pc-next","диагност|производительност|проверка пк"),("r2-clean","очист.*r2|r2.*очист|объ[её]м бакета|лимит r2"),("multi-next","несколько buffer|добавить buffer"),("covers","облож"),("balls-next","шарик|сгенерировать луп|перемешать луп"),('gpu-next','nvenc|nvec|нвенк|кодировщик'),('install-next','установ|setup|компонент'),('release-next','что нового|изменени|обновлен'),('new-series','новый выпуск|повторная нумерация|заново с 1'),('joins-next','стык|склейк|границ|неправильно вырез'),('style-next','проб[ау]|предпросмотр монтаж|нижний текст'),('finish-next','экспорт и нарезка|уведомлен|сигнал|сохранённый проект'),('auto-edit','автомонтаж|автоматическ.*монтаж|склейк|несколько серий'),('montage','монтаж|видеоредактор|луп|сло[ийя]|пресет'),('approval','одобр|убрать видео'),('folders','поменять папк|выбрать папк|изменить папк'),('history','статистик|истори'),('sync','синхрон|сверк'),('models','whisper|cuda|модел'),('background','автозапуск|трей'),('episodes','сезон|номер серии'),('billing','карт[ауые]|платеж|платёж'),('intro','опенинг|эндинг|заставк|рекап|повтор'),('schedule','расписан|врем[яе] публикац'),('watch','watch|вотч|автоматич|папку ready'),('single-publication','вручную|один ролик|одно видео')]
    key=next((k for k,r in special if re.search(r,q)),None) or intent
    found,_=find_topics(topics,q)
    keys=[key]+[t.key for t in found]+[k for k,pattern in FEATURE_ROUTES if re.search(pattern,q)]
    return [row for k in dict.fromkeys(keys) for row in HELP if row[0]==k][:4]

def cues(data):
    out=[]
    for row in data:
        a,b=int(row['start']),int(row['end'])
        if not 0<=a<b or not row['text'].strip():raise ValueError('Проверь текст и время фразы '+str(len(out)+1))
        out.append(sub.Cue(a,b,row['text'].strip(),tuple(row.get('word_starts') or []),row.get('position')))
    return sorted(out,key=lambda x:x.start)

def stamp(ms):
    h,r=divmod(ms,3600000)
    m,r=divmod(r,60000)
    return f'{h:02}:{m:02}:{r//1000:02},{r%1000:03}'

class Features:
    def __init__(self,c,ff,probe,tools):
        self.c,self.ff,self.probe,self.tools=c,ff,probe,tools
        self.folder=c.home/'Черновики'
        self.folder.mkdir(exist_ok=True)
        self.banners={}
        self.accounts={}
        self.auth=self.client=self.session=None
        self.cache=c.home/'season.sqlite3'
        self.last={}
        self.draft_lock=threading.RLock()

    def source(self,key):
        p=self.c.paths[key]
        if self.c.register(p)['id']!=key:raise ValueError('Файл изменился. Добавь его заново.')
        return p

    def draft(self,key):
        self.source(key)
        return self.folder/(key+'.json')

    def notify(self,s):
        self.c.status=s
        percent=re.search(r'(\d+)%',s)
        if percent:self.c.progress=min(100,int(percent[1]))

    def output(self,target):
        self.c.log('Готово · '+target.name)
        f=self.c.register(target)
        self.c.library[f['id']]=f
        return f

    def banner(self,path):
        key=self.c.register(path)['id']
        self.banners[key]=path
        return dict(id=key,name=path.name,image=path.suffix.lower() in ('.png','.jpg','.jpeg'))

    def apply_banners(self,opts,d):
        if not d.get('inserts'):return
        opts.update(split_banner_mode=d['mode'],split_fast=False,insertions=[],key_color='0x0000FF',key_blend=.12,
            key_similarity=.25,fit_mode='Вписать',include_banner_audio=d.get('audio',False),banner_mode='auto')
        for r in d['inserts']:
            path=self.banners[r['id']]
            self.source(r['id'])
            opts['insertions'].append(dict(banner=str(path),time=float(r['time']),duration=float(r['duration']),
                x=float(r['x']),y=float(r['y']),width=float(r['width']),height=float(r['height']),opacity=float(r['opacity']),
                mode='Синий фон MP4 (удалить фон)' if r.get('blue') else 'Общие настройки'))

    def simple(self,cmd,d):
        if cmd=='guide':return guide(d.get('q',''))
        if cmd=='draft':
            with self.draft_lock:
                path=self.draft(d['id'])
                if 'data' in d:
                    _save(path,d['data'])
                    return True
                return bot.load_json(path,{})
        if cmd=='spell':
            issues=[]
            for i,r in enumerate(d['cues']):
                for v in subtitle_spelling.find_issues(r['text'],d['lang']):
                    issues.append(dict(i=i,word=v.word,choices=subtitle_spelling.suggestions(v,d['lang'])[:4]))
                    if len(issues)>=50:return issues
            return issues
        if cmd=='tools':
            path=self.c.root/'.env'
            env=credential_store.load_env(path) if path.exists() else {}
            return dict(region=env.get('ACRCLOUD_REGION','eu-west-1'),container=env.get('ACRCLOUD_CONTAINER_ID',''),
                musicWatch=env.get('ACR_CHECK_WATCH')=='1',models=[m for m in ['base','small','large-v3'] if (self.tools/'whisper'/('ggml-'+m+'.bin')).exists()],
                nvenc=sub.resolve_subtitle_nvenc_ffmpeg(self.ff)!=self.ff,
                cuda=bool(sub.cuda_whisper(self.tools/'whisper'/'whisper-cli.exe')),fonts=list(sub.FONTS),auth=(self.c.home/'tiktok-preview.json').exists())

    def run(self,cmd,d,owner):
        c=self.c
        cancel=owner.cancel_event
        pid=d['pid']
        if cmd in ('speech','srt','burn'):
            path=self.source(d['id'])
            info=probe_media(self.probe,str(path))
            if cmd=='speech':
                model=d['model']
                if model not in ('base','small','large-v3'):raise ValueError('Выбери модель Whisper')
                root=self.tools/'whisper'
                data=sub.transcribe(self.ff,path,root/'whisper-cli.exe',root/('ggml-'+model+'.bin'),d['language'],cancel,self.notify,
                    duration=info.duration,vad_model=root/sub.VAD_MODEL_NAME,checkpoint=self.draft(d['id']).with_suffix('.speech.json'),device=d['device'])
                if data is None:raise ValueError('Распознавание остановлено')
                return [asdict(x) for x in data]
            lines=cues(d['cues'])
            if not lines or lines[-1].start>=info.duration*1000 or any(x.end>round(info.duration*1000)+100 for x in lines):raise ValueError('Проверь длительность видео и фраз')
            if cmd=='srt':
                text='\n\n'.join(f'{i}\n{stamp(x.start)} --> {stamp(x.end)}\n{x.text}' for i,x in enumerate(lines,1))
                target=c.out/(path.stem+'.srt')
                i=1
                while target.exists():
                    i+=1
                    target=c.out/f'{path.stem}_{i}.srt'
                with target.open('x',encoding='utf-8-sig') as f:f.write(text+'\n')
                return target.name
            style=sub.SubtitleStyle(**d['style'])
            if style.font not in sub.FONTS or not 1<=style.size<=20 or not 0<=style.outline<=12 or not 0<=style.x<=100 or not 0<=style.y<=100 or not 1<=style.width<=100:raise ValueError('Проверь параметры шрифта')
            target=available_path(c.out,path.stem+'_sub.mp4')
            result=sub.export_subtitled(self.ff,path,target,info,sub.frame_at(self.ff,path,0).size,lines,style,
                float(d.get('step',0)),cancel,self.notify,use_nvenc=d.get('nvenc',False),recover=True)
            if not result:raise ValueError('Экспорт остановлен')
            return self.output(target)
        if cmd=='analyze':
            paths=[str(self.source(k)) for k in d['ids']]
            local_only=d.get('localOnly') is True
            mal_id='' if local_only else str(d.get('malId') or '').strip()
            if mal_id and (len(paths)!=1 or not re.fullmatch(r'[1-9][0-9]{0,7}',mal_id)):
                raise ValueError('Для одной серии укажи числовой ID аниме из MyAnimeList')
            with SeasonCache(self.cache) as cache:
                eps=analyse_season(self.ff,self.probe,paths,cache,cancel,self.notify,lambda f,e:c.log(f'{Path(f).name} · {e}'),
                                   mal_id=int(mal_id) if mal_id else None,neighbours=d.get('neighbours') is True,local_only=local_only,keep_order=d.get('ordered') is True)
                if cancel.is_set():raise ValueError('Поиск остановлен')
                result=[]
                for ep in eps:
                    key=c.register(Path(ep.source))['id']
                    a=ep.analysis
                    self.last[key]=a.confirmed
                    found={**a.suggested,**a.confirmed}
                    notice=[]
                    if a.notice and not all(k in a.confirmed for k in ('op','ed')):notice.append(a.notice)
                    if not found:
                        notice.append('Границы не найдены. Сравни несколько серий или задай время вручную.')
                    else:
                        if 'op' not in found:notice.append('Отдельный опенинг не найден.')
                        if 'ed' not in found:notice.append('Эндинг не найден.')
                        if a.suggested:notice.append('Проверь неотмеченные фрагменты перед удалением.')
                    result.append(dict(id=key,name=Path(ep.source).name,duration=a.duration,notice=' '.join(notice),
                        spans={k:dict(start=round(s.start,3),end=round(s.end,3),checked=k in a.confirmed)
                               for k,s in {**a.suggested,**a.confirmed}.items()}))
                if not result and not d.get("ordered"):raise ValueError('Нет результатов. Проверь журнал.')
                return result
        if cmd=='trim':
            batch=[]
            for r in d['rows']:
                src=self.source(r['id'])
                media,duration=trim._read_media(self.probe,str(src))
                intervals={k:trim.Interval(float(s['start']),float(s['end'])) for k,s in r['spans'].items() if k in trim.INTERVAL_LABELS and s['checked']}
                if not intervals:continue
                trim.validate_removals(intervals,duration)
                args,length=trim._export_args(self.ff,str(src),duration,intervals,[s for s in media['streams'] if s['codec_type']=='audio'],18)
                batch.append((src,args,length,intervals))
            if not batch:raise ValueError('Отметь хотя бы один отрезок')
            owner.total=len(batch)*100
            for n,(src,args,length,intervals) in enumerate(batch,1):
                tmp=c.out/(uuid.uuid4().hex+'.tmp')
                try:
                    _write_plain(owner,args,str(tmp),length,n,len(batch))
                    if cancel.is_set():raise ValueError('Обработка остановлена')
                    target=available_path(c.out,src.stem+'_trimmed.mp4')
                    commit_new_file(tmp,target)
                    self.output(target)
                    if any(k in intervals for k in ('op','ed')):
                        try:
                            with SeasonCache(self.cache) as cache:
                                ep=SeasonEpisode(str(src),self.ff,self.probe,cache,cancel)
                                ep.analysis=trim.EpisodeAnalysis(ep.duration,intervals,{},[s for s in ep.media['streams'] if s['codec_type']=='audio'])
                                for kind in ('op','ed'):
                                    if kind in intervals:ep.remember(kind,intervals[kind])
                        except Exception as exc:c.log('Не удалось запомнить эталон · '+str(exc))
                finally:tmp.unlink(missing_ok=True)
            return len(batch)
        if cmd=='musicKeys':
            path=c.root/'.env'
            env=credential_store.load_env(path) if path.exists() else {}
            for k in ('ACRCLOUD_TOKEN','ACRCLOUD_REGION','ACRCLOUD_CONTAINER_ID'):
                if d.get(k):env[k]=d[k].strip()
            validate_music_credentials(*(env.get(k,'') for k in ('ACRCLOUD_TOKEN','ACRCLOUD_REGION','ACRCLOUD_CONTAINER_ID')))
            env['ACR_CHECK_WATCH']='1' if d['watch'] else '0'
            credential_store.write_env(path,env)
            return
        if cmd=='music':
            env=credential_store.load_env(c.root/'.env')
            scanner=MusicScanner(env.get('ACRCLOUD_TOKEN',''),env.get('ACRCLOUD_REGION',''),env.get('ACRCLOUD_CONTAINER_ID',''),self.ff,self.probe)
            rows=[]
            for i,key in enumerate(d['ids'],1):
                v=self.source(key)
                self.notify(f'Проверка музыки · {i}/{len(d["ids"])} · {v.name}')
                if cancel.is_set():break
                r=scanner.scan(v,cancel)
                desc='; '.join(f'{stamp(m.start_ms or 0)} – {stamp(m.end_ms or 0)} · {m.artist} — {m.title}' for m in r.matches) or ('Нет звука' if r.no_audio else 'Совпадений нет')
                if r.cleanup_failed:desc+=' · Не удалось удалить задание из ACRCloud'
                rows.append(v.name+' · '+desc)
                c.log(rows[-1])
            return rows
        if cmd=='compare':
            data=insights.scan_buffer(c.root,[pid])
            if data['errors']:raise ValueError(data['errors'][pid])
            return data['profiles'][pid]['rows']
        if cmd=='targets':
            connection = d.get('buffer') or bot.load_json(c.store.get(pid).root/'config.json',{}).get('buffer_id','main')
            accounts = tb.list_buffer_accounts(c.root/'.env', connection)
            if 'buffer' not in d:
                self.accounts = {(connection,x.channel_id):x for x in accounts}
            return [asdict(x) for x in accounts]
        if cmd=='signIn':
            v=credential_store.load_tiktok_settings(c.home/'tiktok-preview.json')
            self.auth=TikTokDesktopAuth(v['backend_url'],v['client_key'],v['backend_access_key'],int(v.get('redirect_port',8765)))
            self.session=self.auth.connect()
            self.client=TikTokClient(self.session.access_token)
            return asdict(self.client.query_creator_info())
        if cmd=='signOut':
            self.auth.disconnect(self.session)
            self.client=self.session=None
            return
        if cmd=='postStatus':
            return asdict(self.client.fetch_status(d['publishId']))
        if cmd=='publish':
            path=self.source(d['id'])
            if any(path.resolve().parent==c.folders(p)[0] for p in c.store.list()):raise ValueError('Сначала убери видео из автоматической очереди')
            if not d.get('confirmed'):raise ValueError('Подтверди отправку')
            if d['target']=='buffer':
                connection = bot.load_json(c.store.get(pid).root/'config.json',{}).get('buffer_id','main')
                if (connection,d['channel']) not in self.accounts:
                    raise ValueError('Выбери канал заново')
                account = self.accounts[connection,d['channel']]
                cover_profile = None
                if d.get('useCover',True):
                    for profile in c.store.list(active_only=True):
                        cfg = bot.load_json(profile.root/'config.json',{})
                        if cfg.get('buffer_id','main') != connection or not cfg.get('cover'):
                            continue
                        cid = cfg.get('target_tiktok_channel_id')
                        name = cfg.get('target_tiktok_channel','').casefold().lstrip('@')
                        org = cfg.get('buffer_organization_name','').casefold()
                        names = {v.casefold().lstrip('@') for v in (account.username,account.display_name) if v}
                        if (cid == account.channel_id if cid else name in names and (not org or org == account.organization_name.casefold())):
                            cover_profile = (profile.root,cfg)
                            break
                post=tb.publish_buffer_video(c.root/'.env',account,path,buffer_id=connection,cover_profile=cover_profile,title=d['caption'],thumbnail_ms=d['cover'],confirmed=True,
                    due_at=datetime.fromisoformat(d['when']) if d.get('when') else None,scheduling_type=d['type'])
                return asdict(post)
            if d.get('when'):raise ValueError('Расписание доступно через Buffer')
            options=PostOptions(title=d['caption'],duration_seconds=c.info(d['id'])['duration'],cover_timestamp_ms=d['cover'],**d['options'])
            ident=self.client.upload_video(path,options,confirmed=True)
            return dict(publishId=ident)
        raise ValueError('Неизвестная операция')

