from pathlib import Path

import pytest

from help_search import assistant_topics, read_topics, reference_text, setup_topic


@pytest.mark.parametrize(('question', 'previous', 'expected'), [
    ('Помоги мне с настройкой программы', '', 'quick-start'),
    ('Я не понимаю, как настроить данные с клаудфлаер р2 и баффер', '', 'r2-fields'),
    ('а в клаудфлаер меня просто карту привязать', '', 'r2-billing'),
    ('а карту нужно привязать?', 'Как настроить Cloudflare R2 и Buffer?', 'r2-billing'),
    ('Де взяти ключі для сховища R2?', '', 'r2-credentials'),
    ('Де прив’язати банківську картку до R2?', '', 'r2-billing'),
    ('Where do I get my Buffer API key?', '', 'buffer-api'),
    ('How do I find my R2 public URL?', '', 'r2-public-url'),
    ('Почему Cloudflare R2 выдаёт 403?', '', 'r2-check'),
    ('Придумай начало для видео о собаке', '', None),
])
def test_connection_question_routes_to_verified_help(question, previous, expected):
    assert setup_topic(question, previous) == expected


@pytest.mark.parametrize(('locale', 'filename'), [
    ('ru', 'README.ru.md'), ('uk', 'README.uk.md'), ('en', 'README.md'),
])
def test_packaged_guides_supply_fields_and_billing(locale, filename):
    root = Path(__file__).resolve().parents[1]
    topics = {topic.key: topic for topic in read_topics(root / filename, locale) if topic.key}
    assert 'quick-start' in topics
    assert 'Generate API Key' in topics['buffer-api'].text
    assert 'dash.cloudflare.com' in topics['r2-billing'].text
    assert '10' in topics['r2-billing'].text
    fields = topics['r2-fields'].text
    assert all(f'• {name} —' in fields for name in (
        'Buffer API Key', 'R2 Endpoint', 'R2 Access Key ID', 'R2 Secret Access Key', 'R2 Bucket', 'R2 Public URL',
    ))


@pytest.mark.parametrize(('locale', 'filename', 'question', 'previous_key', 'topic_key', 'phrase'), [
    ('ru', 'README.ru.md', 'Как сделать чтобы я кидал видео в папку и она сама их выкладывала?', '', 'watch', 'Включить WATCH'),
    ('ru', 'README.ru.md', 'А если закрою программу?', 'watch', 'watch', 'принятые Buffer публикации'),
    ('ru', 'README.ru.md', 'А как сдвинуть реплику выше?', 'subtitles', 'subtitles', '↑'),
    ('ru', 'README.ru.md', 'Как добавить баннер в каждую часть?', '', 'split-videos', 'каждой части'),
    ('ru', 'README.ru.md', 'Где хранятся настройки установленной программы JetVideo?', '', 'workspace', 'JetVideo Data'),
    ('ru', 'README.ru.md', 'Могу ли я через JetVideo выгрузить видео на YouTube?', '', 'accounts', 'YouTube и Instagram в JetVideo не поддерживаются'),
    ('uk', 'README.uk.md', 'Як відновити нарізку після того, як зникло світло?', '', 'recovery', 'Продовжити нарізку'),
    ('en', 'README.md', 'How do I check the song copyright?', '', 'music-check', 'Check ready'),
    ('en', 'README.md', 'Where do I change the time zone?', '', 'first-publication', 'Time zone'),
    ('ru', 'README.ru.md', 'Как убрать опенинг в серии?', '', 'episode-trim', 'Проверить отрезки'),
    ('uk', 'README.uk.md', 'Як увімкнути схвалення в WATCH?', '', 'approval', 'Схвалити й надіслати'),
    ('en', 'README.md', 'Can I use NVIDIA CUDA for subtitles?', '', 'acceleration', 'NVENC'),
])
def test_product_questions_use_the_relevant_guide_passage(locale, filename, question, previous_key, topic_key, phrase):
    root = Path(__file__).resolve().parents[1]
    matches, confident = assistant_topics(read_topics(root / filename, locale), question, previous_key=previous_key)
    assert confident
    assert len(matches) == 1
    assert matches[0].key == topic_key
    assert phrase in reference_text(matches[0], question)


def test_chat_keeps_creative_questions_and_offers_choices_when_publishing_is_ambiguous():
    root = Path(__file__).resolve().parents[1]
    topics = read_topics(root / 'README.ru.md', 'ru')
    assert assistant_topics(topics, 'Можешь придумать хештеги для прогулки?') is None
    matches, confident = assistant_topics(topics, 'Как выложить видео?')
    assert not confident
    assert [topic.key for topic in matches] == ['single-publication', 'watch']
