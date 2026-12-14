import pytest

from i18n import catalog
from watch_log import parse_watch_event


def localized(message, locale):
    return message if locale == 'ru' else catalog(locale)[message]


def emphasized(event):
    return [event.message[start:end] for start, end in event.highlights]


@pytest.mark.parametrize('locale', ('ru', 'uk', 'en'))
def test_buffer_queue_load_has_its_own_category_and_counts(locale):
    message = localized('Buffer queue: {0}/{1}; свободно {2}.', locale).format(5, 10, 5)
    line = f'[2026-12-09 12:34:56] [JOJO 1-6] {message}\n'

    event = parse_watch_event(line)

    assert (event.time, event.profile, event.message) == ('12:34:56', 'JOJO 1-6', message)
    assert (event.kind, event.tone, event.queue) == ('queue', 'queue', (5, 10))
    assert emphasized(event) == ['5/10', '5']
    assert event.raw == line


def test_queue_repeats_ignore_clock_but_preserve_profile_and_occupancy():
    first = parse_watch_event('[12:00:01] [SBR] Buffer queue: 10/10; свободно 0.')
    second = parse_watch_event('[12:05:27] [SBR] Buffer queue: 10/10; свободно 0.')
    assert first.repeat_key == second.repeat_key
    assert first.repeat_key != parse_watch_event(second.raw.replace('[SBR]', '[OPM]')).repeat_key
    assert first.repeat_key != parse_watch_event(second.raw.replace('10/10', '5/10')).repeat_key


@pytest.mark.parametrize('locale', ('ru', 'uk', 'en'))
def test_no_new_video_and_successful_checks_are_distinct(locale):
    idle = localized('Новых видео для очереди нет. Поддерживаются MP4, MOV и WebM с любыми именами.', locale)
    r2 = localized('R2 OK: запись, публичное чтение и удаление работают.', locale)
    waiting = parse_watch_event(idle)
    checked = parse_watch_event(r2)
    assert (waiting.kind, waiting.tone) == ('routine', 'muted')
    assert (checked.kind, checked.tone) == ('check', 'success')
    assert waiting.queue is None and waiting.repeat_key
    assert checked.repeat_key


def test_connection_message_highlights_organization_and_actual_target():
    event = parse_watch_event('[11:43:22] [SBR] Buffer OK: Media Team -> @series.channel')
    assert (event.kind, event.tone) == ('check', 'success')
    assert emphasized(event) == ['Media Team', '@series.channel']


@pytest.mark.parametrize('locale', ('ru', 'uk', 'en'))
def test_posted_event_highlights_part_and_filename(locale):
    message = localized('✓ Часть {0} опубликована -> posted/', locale).format(42)
    event = parse_watch_event(f'[11:43:22] [OPM] {message} · Эпизод 42 финал.mp4 · @channel')

    assert (event.kind, event.tone) == ('publication', 'success')
    assert emphasized(event) == [message[2:].split(' 42')[0] + ' 42', 'Эпизод 42 финал.mp4', '@channel']
    assert not event.repeat_key


@pytest.mark.parametrize('prefix', ('Загружено в R2', 'Завантажено в R2', 'Uploaded to R2'))
def test_r2_upload_and_its_confirmation_are_distinct(prefix):
    uploading = parse_watch_event('R2: Episode 07 final.webm (29.8 MB)')
    complete = parse_watch_event(f'✓ {prefix}: Episode 07 final.webm')

    assert (uploading.kind, uploading.tone) == ('publication', 'info')
    assert (complete.kind, complete.tone) == ('publication', 'success')
    assert emphasized(uploading) == emphasized(complete) == ['Episode 07 final.webm']


def test_multiline_error_keeps_details_and_original_text():
    raw = '[2026-12-09 12:34:56] [SBR] ✕ Ошибка WATCH: недоступен Buffer\nОтвет API: 503\n'
    event = parse_watch_event(raw)

    assert (event.kind, event.tone) == ('error', 'error')
    assert event.message == 'Ошибка WATCH: недоступен Buffer\nОтвет API: 503'
    assert event.raw == raw
    assert event.repeat_key is None


def test_music_progress_is_not_queue_occupancy():
    event = parse_watch_event('[12:34:56] Checking music 2/7 · Clip 42.mov')
    assert (event.kind, event.tone, event.queue) == ('check', 'info', None)
    assert emphasized(event) == ['2/7', 'Clip 42.mov']


def test_music_warning_reaches_error_filter_and_retains_file_and_details():
    event = parse_watch_event('[12:34:56] [OPM] ⚠ Clip 42.mov · Check incomplete · Network unavailable.')
    assert (event.kind, event.tone) == ('error', 'warning')
    assert emphasized(event) == ['Clip 42.mov']


@pytest.mark.parametrize('prefix', ('На одобрение', 'На схвалення', 'Ready for approval'))
def test_approval_candidate_is_an_informational_publication_event(prefix):
    event = parse_watch_event(f'[12:00:01] [OPM] {prefix}: Clip 42.mov')
    assert (event.kind, event.tone, emphasized(event)) == ('publication', 'info', ['Clip 42.mov'])


def test_unknown_line_remains_visible_and_only_visual_frame_is_removed():
    line = '\n──── WATCH: 3 аккаунт(ов) ────\n'
    event = parse_watch_event(line)
    assert (event.time, event.profile, event.kind, event.tone) == ('', '', 'info', 'info')
    assert event.message == 'WATCH: 3 аккаунт(ов)'
    assert event.raw == line
