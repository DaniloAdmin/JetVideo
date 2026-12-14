from local_qwen import build_messages, format_caption_reply


def test_caption_reply_keeps_at_most_six_distinct_hashtags():
    reply = 'Прогулка с собакой!\n\n#Собака #собака #прогулка #тропа #лапки #лето #парк #вечер'
    assert format_caption_reply(reply) == 'Прогулка с собакой!\n\n#Собака #прогулка #тропа #лапки #лето #парк'


def test_chat_gets_jetvideo_role_without_a_guide_excerpt():
    messages = build_messages('chat', 'В какой программе ты работаешь?', 'ru',
                              history=(('Привет!', 'Привет!'),))
    assert messages[0]['role'] == 'system'
    assert 'the built-in local Qwen assistant in JetVideo' in messages[0]['content']
    assert 'automatically publishing videos to TikTok' in messages[0]['content']
    assert 'you cannot publish videos yourself' in messages[0]['content']
    assert messages[1:] == [
        {'role': 'user', 'content': 'Привет!'},
        {'role': 'assistant', 'content': 'Привет!'},
        {'role': 'user', 'content': 'В какой программе ты работаешь?'},
    ]


def test_subtitle_request_keeps_the_dedicated_proofreading_prompt():
    messages = build_messages('subtitles', 'Привет.', 'ru')
    assert messages[0]['content'].startswith('Copyedit these subtitles')
    assert 'JetVideo' not in messages[0]['content']
