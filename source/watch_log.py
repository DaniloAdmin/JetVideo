"""Presentation data for the existing publisher log format."""

from dataclasses import dataclass
import re


_STAMP = re.compile(r'^\[(?:\d{4}-\d{2}-\d{2} )?(?P<time>\d{2}:\d{2}:\d{2})\][ \t]*')
_PROFILE = re.compile(r'^\[(?P<profile>[^\r\n]+?)\][ \t]+')
_MARKER = re.compile(r'^(?P<icon>[✓✔✅⚠✕✗❌⛔↷])\ufe0f?[ \t]*')

_ERROR = re.compile(
    r'^(?:(?:критическая |неожиданная )?ошибк[аи]|(?:критична |неочікувана )?помилк[аи]|'
    r'(?:critical |unexpected )?errors?|\w+(?:Error|Exception))(?=[: \t]|$)|'
    r'^(?:не удалось|не вдалося|could not|unable to|failed to)\b', re.I,
)
_QUEUE = re.compile(r'^(?:(?:Post for Me|Zernio) queue|Buffer queue|очередь Buffer|черга Buffer|Buffer:\s*(?:очередь|черга|queue))\s*:', re.I)
_RATIO = re.compile(r'\b(\d+)\s*/\s*(\d+)\b')
_FREE = re.compile(r'(?:свободно\s+|вільних місць:\s*)(\d+)|(\d+)(?=\s+slots? available)', re.I)
_ROUTINE = re.compile(
    r'^(?:нет новых|новых (?:видео|файлов)|немає нових|no new|в ready нет видео|'
    r'у ready немає відео|there are no videos in ready|пропущены имена|пропущені назви|'
    r'skipped filenames|если ты удалил посты|якщо (?:ти видалив дописи|ви видалили публікації)|'
    r'if you (?:deleted|removed) posts)\b', re.I,
)
_CONNECTION = re.compile(r'^(?:(?:Buffer|Post for Me|Zernio) OK:|R2 OK:|R2: запис, публічне читання)', re.I)
_CHECK_PASSED = re.compile(
    r'^(?:проверка завершена успешно|перевірку пройдено|check passed|сверка очереди завершена|'
    r'звірку черги завершено|queue check complete|проверка музыки завершена|'
    r'перевірку музики завершено|music check complete|успешно:|успішно:|successful:)|'
    r'\s·\s(?:совпадений нет|збігів немає|no matches)\b', re.I,
)
_CHECK_RUNNING = re.compile(r'^(?:проверка музыки|перевірка музики|music check|checking music)\b', re.I)
_PUBLISH_SUCCEEDED = re.compile(
    r'^(?:част[ьи]|частин[ауиі]|part)\s+\d+\s+(?:опубликована|опубліковано|published|'
    r'добавлена в (?:Buffer|Post for Me|Zernio)|додано до Buffer|added to Buffer)\b|'
    r'^(?:видео загружено|відео завантажено|video uploaded|upload complete|'
    r'загружено в R2|завантажено в R2|uploaded to R2)\b', re.I,
)
_UPLOAD_START = re.compile(r'^R2:\s*(?P<file>[^\r\n]+\.(?:mp4|mov|webm))(?=\s*\()', re.I)
_APPROVAL_PENDING = re.compile(r'^(?:на одобрение|на схвалення|(?:ready )?for approval):', re.I)
_FULL_FILE = re.compile(
    r'(?:^|[:·][ \t]+)((?:[a-z]:[\\/])?[^:\r\n·]+?\.(?:mp4|mov|webm))'
    r'(?=[ \t]*(?:[:·]|->|→|$))', re.I,
)
_FILE = re.compile(r'(?<![\w.-])[\w.@()+-]+\.(?:mp4|mov|webm)\b', re.I)
_CHANNEL = re.compile(r'(?<![\w@])@\w+(?:[.-]\w+)*')
_BUFFER_TARGET = re.compile(r'^(?:Buffer|Post for Me|Zernio) OK:\s*(.+?)\s+(?:->|→)\s+([^\r\n]+)', re.I)
_PART = re.compile(r'\b(?:част[ьи]|частин[ауиі]|part)\s+\d+\b', re.I)


@dataclass(frozen=True)
class WatchEvent:
    raw: str
    time: str
    profile: str
    message: str
    kind: str
    tone: str
    queue: tuple[int, int] | None
    highlights: tuple[tuple[int, int], ...]

    @property
    def repeat_key(self) -> tuple[str, str, str] | None:
        if self.kind in ('routine', 'queue') or _CONNECTION.match(self.message):
            return self.kind, self.profile, self.message
        return None


def _classify(message: str, icon: str) -> tuple[str, str]:
    if icon in ('✕', '✗', '❌', '⛔') or _ERROR.match(message):
        return 'error', 'error'
    if icon == '⚠':
        return 'error', 'warning'
    if icon == '↷' or _ROUTINE.match(message):
        return 'routine', 'muted'
    if _QUEUE.match(message):
        return 'queue', 'queue'
    if _PUBLISH_SUCCEEDED.search(message):
        return 'publication', 'success'
    if _UPLOAD_START.match(message) or _APPROVAL_PENDING.match(message):
        return 'publication', 'info'
    if _CONNECTION.match(message) or _CHECK_PASSED.search(message):
        return 'check', 'success'
    if _CHECK_RUNNING.match(message):
        return 'check', 'info'
    if icon in ('✓', '✔', '✅'):
        return 'info', 'success'
    return 'info', 'info'


def _highlights(message: str, kind: str) -> tuple[tuple[int, int], ...]:
    spans = [match.span() for pattern in (_FILE, _CHANNEL, _PART, _RATIO) for match in pattern.finditer(message)]
    spans.extend(match.span(1) for match in _FULL_FILE.finditer(message))
    for pattern in (_UPLOAD_START, _BUFFER_TARGET):
        if match := pattern.match(message):
            spans.extend(match.span(group) for group in range(1, len(match.groups()) + 1))
    if kind == 'queue':
        spans.extend(match.span(match.lastindex) for match in _FREE.finditer(message))
    merged: list[tuple[int, int]] = []
    for start, end in sorted(spans):
        if merged and start < merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return tuple(merged)


def parse_watch_event(line: str) -> WatchEvent:
    """Read one complete log record, preserving its original text for copying."""
    message = line.strip()
    time = profile = icon = ''
    if stamp := _STAMP.match(message):
        time = stamp['time']
        message = message[stamp.end():]
        if context := _PROFILE.match(message):
            profile = context['profile']
            message = message[context.end():]
    if marker := _MARKER.match(message):
        icon = marker['icon']
        message = message[marker.end():]
    if message.startswith('──') and message.endswith('──'):
        message = message.strip('─ ').strip()
    kind, tone = _classify(message, icon)
    queue = None
    if kind == 'queue' and (ratio := _RATIO.search(message)):
        if max(len(ratio[1]), len(ratio[2])) <= 10:
            queue = (int(ratio[1]), int(ratio[2]))
    return WatchEvent(line, time, profile, message, kind, tone, queue, _highlights(message, kind))
