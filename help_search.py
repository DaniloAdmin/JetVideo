from dataclasses import dataclass
from pathlib import Path
import re


HEADING = re.compile(r'^##\s+(.+)$')
ANCHOR = re.compile(r'^<a name="([a-z0-9-]+)"></a>$')
LINK = re.compile(r'!?(\[([^\]]+)\])\([^)]*\)')
WORD = re.compile(r"[^\W_]+")
COMMON = set(
    'как мне а и где ли что это для на чтобы можно чем из в мы там тут не '
    'як мені та чи що це для щоб можна чим із у тут де або '
    'how do i can to and for a an in is it the of where what my does you with please'.split()
)
HINTS = {
    'buffer-api': r'бафф?ер|бафер|buffer',
    'r2-bucket': r'бакет|bucket|сховищ|хранилищ',
    'r2-credentials': r'endpoint|access key|secret|s3|ключ.{0,18}(r2|cloudflare)|(r2|cloudflare).{0,18}ключ',
    'r2-public-url': r'public url|публичн\w* (url|адрес|ссыл)|публічн\w* (url|адрес|посил)',
    'captions-and-tags': r'х[еэ]штег|хешт[еє]г|hashtags?|тег\w*|(^|\W)tags?($|\W)|caption|подпис[ьи]|підпис|шаблон',
    'first-publication': r'autopost|automatic|schedule|расписан|розклад|\bwatch\b|\bready\b|автопубл|очеред|черг',
    'single-publication': r'один (ролик|видео)|одне відео|single (post|video)|only one|вручную|вручну|manually',
    'split-videos': r'нарез|наріз|порез|поріз|розріз|split|cut',
    'subtitles': r'субтитр|subtitle|\bsrt\b|распозна|розпізна|whisper',
    'music-check': r'музык|музик|авторск|авторськ|copyright|music|acrcloud',
    'recovery': r'отключ|вимкнен|power outage|возобнов|віднов',
    'banners': r'бан[н]?ер|banners?',
}
PUBLICATION = re.compile(r'вылож|выклад|виклас|опубли|опублі|публ[іи]ку|загрузить в тик|завантажити в|залити в|\bpublish\b|\bpost\b')
TAGS = re.compile(r'х[еэ]шт[еє]г|hashtags?|\{hashtags\}|(^|\W)(тег\w*|tags?)($|\W)')
R2 = re.compile(r'cloud\s*flare|(?:клауд|клоуд)\s*фл(?:а[йиеєэ]?|[эеє])р|\b[rр]2\b')
BUFFER = re.compile(r'\bbuffer\b|бафф?ер|буффер')
BILLING = re.compile(
    r'\bкартк?[уыаії]\b|банков|банків|оплат|плат[еі]ж|бесплат|безкоштов|сколько стоит|скільки коштує|'
    r'тариф|спиш|\bbilling\b|\bpayment\b|\bcard\b|\bpricing\b|\bfree\b'
)
KEYS = re.compile(r'access key|secret|ключ|токен|\btoken\b|\bapi\b|\bs3\b|endpoint')
FIELDS = re.compile(r'пол[ея]|заполни|заповни|встав|\bfields?\b|\bfill\b|\bpaste\b')
PUBLIC_URL = re.compile(r'public\s+(?:url|access)|r2\.dev|публичн|публічн|публичный адрес')
SETUP_GUIDE_KEYS = frozenset({
    'quick-start', 'connections', 'buffer-api', 'r2-billing', 'r2-bucket', 'r2-credentials',
    'r2-public-url', 'r2-fields', 'r2-check',
})
FEATURE_ROUTES = (
    ('episode-trim', r'опен[иі]нг|енд[иі]нг|эндинг|рекап|aniskip|заставк|проверить отрезки|перевірити відрізки|\b(?:intro|outro|opening|ending|recap|review cuts)\b'),
    ('approval', r'одобр|схвал|затвердж|подтвержд\w*.{0,16}публик|approv(?:e|al|ing)|review before sending'),
    ('acceleration', r'\b(?:cuda|nvenc|nvdec|nvidia|gpu)\b|видеокарт|відеокарт|видеоускор'),
    ('queue-cleanup', r'(?:очист|почист|удал|видал|clear|delete).{0,35}scheduled|scheduled.{0,25}(?:удал|очист|видал|delete|clear)'),
    ('workspace', r'jetvideo data|appdata|рабоч\w* папк|робоч\w* (?:тек|папк)|\bworkspace\b|где.{0,18}(?:хранятся|лежат).{0,25}настрой|де.{0,18}зберіга.{0,25}налаш|where.{0,25}(?:settings|data).{0,15}(?:stored|kept)|(?:переустанов|перевстанов|reinstall)|(?:перенес|перен[ео]ст|move).{0,25}(?:настрой|програм|диск|settings|app|drive)'),
    ('models', r'\bqwen\b|кв[эе]н|large[ -]?v3|whisper (?:base|large|small)|(?:установ|встанов|install).{0,18}whisper|модел\w*.{0,15}(?:субтитр|распозна|розпізна)'),
    ('recovery', r'(?:выруб|отключ|выключ).{0,18}(?:свет|электр|питан)|вимк.{0,18}світл|світл.{0,12}зник|зник.{0,12}світл|power (?:outage|cut)|(?:возобнов|продовж|віднов|resume).{0,27}(?:нарез|наріз|распозна|розпізна|экспорт|експорт|split|export|recogn)'),
    ('history', r'\b(?:uncertain|posted|sent|scheduled|uploaded)\b|истори\w*.{0,12}публикац|історі\w*.{0,12}публікац|post(?:ing)? history|почему.{0,18}(?:не выш|пропущ|не отправ|не загруз)|чому.{0,18}(?:не вийш|пропущ|не надісл)|where.{0,22}post.{0,10}status'),
    ('music-check', r'музык|музик|авторск|авторськ|copyright|music check|acrcloud'),
    ('split-videos', r'(?:бан[н]?ер|banner).{0,30}(?:кажд|кожн|every|each)'),
    ('banners', r'бан[н]?ер|\bbanners?\b|стоп.кадр.{0,16}(?:реклам|встав)'),
    ('subtitles', r'субтитр|subtitle|\bsrt\b|распозна\w*.{0,12}реч|розпізна\w*.{0,12}мов|transcri|таймкод.{0,15}фраз|(?:удал|добав|видал|додати).{0,12}(?:фразу|реплик)'),
    ('split-videos', r'нарез|наріз|порез|поріз|розріз|перекодир|перекоду|ключев\w* кадр|ключов\w* кадр|коротк\w* (?:хвост|остаток|залишок)|split.{0,17}(?:video|clip|part)|\bkeyframes?\b|re-?encod'),
    ('captions-and-tags', r'х[еэ]шт[еє]г|\btags?\b|season|episode|сезон|серии|серії|\{(?:part|episode|season|filename|hashtags)\}|(?:шаблон|сохран).{0,15}(?:подпис|описан)|caption.{0,14}template'),
    ('statistics', r'статист|statistics|analytics|метрик|metrics|лайк|просмотров|просмотры|переглядів|синхрон|\bsync\b'),
    ('single-publication', r'(?:один|одно|одного) (?:ролик|видео)|одн(?:е|ого) (?:відео|ролик)|single (?:post|video)|only one|\bприватн|конфиденциальн|\bprivacy\b|visibility|обложк|обкладин|cover frame|предпросмотр.{0,12}публикац'),
    ('first-publication', r'часов\w*.{0,10}(?:зон|пояс)|по киев|за київ|\b(?:kyiv|utc)\b|расписан|розклад|запланир|запланув|time\s?zone|windows?.{0,12}schedule|schedule.{0,12}windows?'),
    ('watch', r'\bwatch\b|\bready\b|автопубл|automatic.{0,10}post|automatically.{0,10}post|(?:автоматическ|автоматичн).{0,18}(?:вылож|выклад|публи|публі)|(?:кида|закин|видео в папк|відео в тек).{0,45}(?:вылож|выклад|публи|публі)|куда.{0,15}(?:кид|закин)'),
    ('accounts', r'(?:youtube|instagram|ютуб|инстаграм|інстаграм)|\bпрофил[ьяеий]|\bпрофіл|аккаунт|акаунт|\bprofiles?\b|tiktok channel|канал.{0,10}(?:тикток|tiktok)'),
    ('first-run', r'\bandroid\b|андроид|\bios\b|\bmacos\b|с телефона|на телефон|на смартфон|system requirements'),
)
APP_QUESTION = re.compile(r'jet\s?video|джет\s?видео|в (?:нашей |вашей |этой )?программе|у (?:цій |вашій )?програмі|in (?:this|your) app')
FOLLOWUP = re.compile(r'^(?:а\s|и\s|а\?|то есть|тобто|так\s|а?\s*чи\s|а?\s*якщо\s|and\s|what about|does it|where exactly)')
CREATIVE = re.compile(r'^(?:можешь\s+|можеш\s+|can you\s+|please\s+)?(?:придум|сгенерир|вигад|згенер|suggest\b|write\b|give me (?:ideas|hashtags))')


@dataclass(frozen=True)
class HelpTopic:
    path: Path
    section: int
    title: str
    key: str
    text: str


def _read_sections(path):
    sections = []
    title, key, pending = '', '', ''
    lines = []
    fenced = False
    field_header = False

    def finish():
        if title:
            sections.append(HelpTopic(path, len(sections) + 1, title, key, '\n'.join(lines).strip()))

    for line in path.read_text(encoding='utf-8-sig').splitlines():
        if line.startswith('```'):
            fenced = not fenced
            continue
        if not fenced:
            if anchor := ANCHOR.fullmatch(line):
                pending = anchor[1]
                continue
            if heading := HEADING.match(line):
                finish()
                title, key, pending = heading[1], pending, ''
                lines = []
                field_header = False
                continue
            if line.startswith('!['):
                continue
            if line.startswith('|'):
                if key != 'r2-fields':
                    continue
                if not field_header:
                    field_header = True
                    continue
                field, value = (part.strip() for part in line.strip('|').split('|', 1))
                if re.fullmatch(r'[-:]+', field):
                    continue
                line = f'• {field} — {value}'
            line = LINK.sub(r'\2', line).replace('**', '').replace('`', '').lstrip('# ')
        lines.append(line)
    finish()
    return sections


def read_topics(readme, locale):
    suffix = '' if locale == 'en' else f'.{locale}'
    topics = _read_sections(readme)
    buffer, *steps = _read_sections(readme.parent / 'docs' / f'BUFFER_SETUP{suffix}.md')
    topics.append(HelpTopic(buffer.path, buffer.section, 'Buffer API', 'buffer-api',
                            '\n\n'.join(step.text for step in (buffer, *steps))))
    topics.extend(_read_sections(readme.parent / 'docs' / f'R2_SETUP{suffix}.md'))
    return topics


def _normalize(text):
    return text.casefold().replace('ё', 'е')


def setup_topic(question, previous_question=''):
    text = _normalize(question)
    r2, buffer = R2.search(text), BUFFER.search(text)
    previous = _normalize(previous_question)
    if BILLING.search(text) and (r2 or (not buffer and R2.search(previous))):
        return 'r2-billing'
    if r2 and buffer:
        return 'r2-fields'
    if r2:
        if PUBLIC_URL.search(text):
            return 'r2-public-url'
        if re.search(r'\b403\b|accessdenied|провер[кя]|перев[іи]р', text):
            return 'r2-check'
        if FIELDS.search(text):
            return 'r2-fields'
        return 'r2-credentials' if KEYS.search(text) else 'r2-bucket'
    if buffer:
        return 'buffer-api'
    if FIELDS.search(text) and (R2.search(previous) or BUFFER.search(previous)):
        return 'r2-fields'
    if re.search(r'(?:настрой|налашту|set\s?up).{0,26}(?:программ|програм|jetvideo)', text):
        return 'quick-start'
    if re.search(r'(?:где|куда|як|де|where|how).{0,25}(?:подключени|підключенн|\bconnections\b)', text):
        return 'r2-fields'
    return None


def _terms(text):
    return {word for word in WORD.findall(_normalize(text)) if len(word) > 2 and word not in COMMON}


def _matches(terms, text):
    words = _terms(text)
    return sum(any(term[:max(4, len(term) - 2)] == word[:max(4, len(term) - 2)] for word in words)
               for term in terms)


def find_topics(topics, question):
    text = _normalize(question)
    terms = _terms(text)
    routes = [key for key, pattern in HINTS.items() if re.search(pattern, text)]
    if 'buffer-api' in routes and not re.search(r'ключ|key|токен|token|\bapi\b', text):
        routes.remove('buffer-api')
    if PUBLICATION.search(text) and not routes:
        return [topic for topic in topics if topic.key in ('first-publication', 'single-publication')], False
    if not routes:
        if re.search(r'cloudflare|\br2\b|(?:клауд|клоуд)фл[эе]р', text):
            routes.append('r2-bucket')
        elif re.search(HINTS['buffer-api'], text):
            routes.append('connections')
    ranked = []
    for topic in topics:
        head = _matches(terms, topic.title)
        route = topic.key in routes
        score = 7 * int(route) + 3 * head + _matches(terms, topic.text)
        if score > 1 and (route or head):
            ranked.append((route, score, topic))
    ranked.sort(key=lambda item: item[:2], reverse=True)
    if not ranked:
        return [], False
    return [item[2] for item in ranked[:3]], ranked[0][0] or len(ranked) == 1 or ranked[0][1] > ranked[1][1]


def assistant_topics(topics, question, *, previous_question='', previous_key='', guide_only=False):
    text = _normalize(question)
    if not guide_only and CREATIVE.match(text):
        return None
    setup = setup_topic(question, previous_question)
    feature = next((key for key, pattern in FEATURE_ROUTES if re.search(pattern, text)), None)
    has_named_setting = (setup == 'buffer-api' and KEYS.search(text)) or (
        setup == 'r2-bucket' and re.search(r'бакет|\bbucket\b|хранилищ|сховищ', text)
    )
    if setup in ('buffer-api', 'r2-bucket', 'quick-start') and not has_named_setting:
        key = feature or setup
    else:
        key = setup or feature
    by_key = {topic.key: topic for topic in topics}
    if key:
        return ([by_key[key]], True) if key in by_key else ([], False)
    if previous_key in by_key and FOLLOWUP.match(text):
        return [by_key[previous_key]], True
    if PUBLICATION.search(text):
        return [by_key[key] for key in ('single-publication', 'watch') if key in by_key], False
    if APP_QUESTION.search(text) and re.search(r'что.{0,25}уме|що.{0,24}вмі|what can|что это за', text):
        return ([by_key['quick-start']], True) if 'quick-start' in by_key else ([], False)
    if guide_only:
        return find_topics(topics, question)
    if APP_QUESTION.search(text):
        return ([by_key['quick-start']] if 'quick-start' in by_key else []), False
    return None


def excerpt(topic, question):
    chunks = [chunk for chunk in re.split(r'\n\s*\n', topic.text)
              if len(chunk.strip()) >= 45]
    if topic.key == 'captions-and-tags' and TAGS.search(_normalize(question)):
        chunks = [chunk for chunk in chunks if TAGS.search(_normalize(chunk))] or chunks
    terms = _terms(question)
    passage = max(chunks, key=lambda chunk: _matches(terms, chunk), default=topic.text)
    return passage if len(passage) <= 800 else passage[:800].rsplit(' ', 1)[0] + '…'


def reference_text(topic, question):
    if topic.key in SETUP_GUIDE_KEYS or len(topic.text) <= 2000:
        return topic.text
    passage = excerpt(topic, question)
    text = _normalize(question)
    if topic.key == 'music-check':
        chunks = topic.text.split('\n\n')
        if KEYS.search(text):
            marker = re.compile('Personal Access Token', re.IGNORECASE)
        elif re.search(r'контейнер|container', text):
            marker = re.compile('Audio Fingerprinting', re.IGNORECASE)
        else:
            marker = re.compile(r'(?:check|проверить|перевірити) ready', re.IGNORECASE)
        return next((chunk for chunk in chunks if marker.search(chunk)), passage)
    if topic.key == 'subtitles':
        chunks = re.split(r'\n\s*\n|\n(?=\d+\.\s)', topic.text)
        if re.search(r'сдвин|перемес|пересун|посуну|swap|move.{0,8}(?:cue|line)', text):
            return next((chunk for chunk in chunks if '↑' in chunk), passage)
        if re.search(r'удал|видал|delete', text):
            return next((chunk for chunk in chunks if 'Delete' in chunk), passage)
        if re.search(r'язык|украин|україн|\bмов|language', text):
            passage = next((chunk for chunk in chunks if 'Whisper Base' in chunk), passage)
        first_step = chunks[0]
        if first_step not in passage and not passage.startswith('1.'):
            return first_step + '\n\n' + passage
    return passage
