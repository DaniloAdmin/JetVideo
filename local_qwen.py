from __future__ import annotations

import json
import os
from pathlib import Path
import re
import secrets
import socket
import subprocess
from threading import Event, Lock
import time

import requests

from app_info import application_folder
from i18n import tr


MODEL_NAME = 'Qwen3.5-2B-Q4_K_M.gguf'
MAX_INPUT = 1600
LANGUAGE_NAMES = {'ru': 'Russian', 'uk': 'Ukrainian', 'en': 'English'}
HASHTAG = re.compile(r'(?<!\w)#\w+')
JETVIDEO_ROLE = (
    'You are the built-in local Qwen assistant in JetVideo. JetVideo is a Windows app for splitting videos, '
    'creating subtitles, and scheduling and automatically publishing videos to TikTok. '
    'When asked who you are or what app you are in, identify yourself as the JetVideo assistant.'
)
MODE_PROMPTS = {
    'subtitles': ('Copyedit these subtitles with the smallest possible changes. Fix clear typos, grammar and punctuation. '
                  'Keep the original language, vocabulary, meaning and line order. Copy each character name as written '
                  'except for capitalization. For example, Петро stays Петро. Do not translate or paraphrase. '
                  'Keep all timestamps, numbers and placeholders. Return only the corrected dialogue.'),
    'caption': ('Write one short TikTok caption and 3 to 6 distinct, relevant hashtags based on the user’s topic. '
                'Put the hashtags on a separate line. Avoid adding details that the topic does not provide.'),
    'chat': (
        'Have a friendly, natural conversation. Give a short, direct reply in plain text. '
        'JetVideo can watch the ready folder, apply caption and hashtag templates, and queue videos for publishing '
        'through Buffer. Automatic publishing requires configuring Buffer and Cloudflare R2. '
        'Do not assume the user has already connected their accounts or configured automatic publishing. '
        'You help with explanations and text suggestions. You only see messages the user sends you. '
        'You cannot see or modify their accounts, settings or video queue, and you cannot publish videos yourself. '
        'For detailed setup, billing, credentials, or web addresses, refer users to the JetVideo guide. '
        'Do not guess any URLs, menu paths, permissions, or payment requirements. Never ask for secret keys or cards.'
    ),
}


class QwenError(RuntimeError):
    pass


class QwenCancelled(QwenError):
    pass


def qwen_files() -> tuple[Path, Path] | None:
    folder = application_folder() / 'tools' / 'qwen'
    server = folder / 'runtime' / 'llama-server.exe'
    model = folder / MODEL_NAME
    if server.is_file() and model.is_file():
        return server, model
    return None


def build_messages(mode: str, prompt: str, locale: str, *,
                   history: tuple[tuple[str, str], ...] = ()) -> list[dict[str, str]]:
    system = MODE_PROMPTS[mode]
    if mode == 'chat':
        system = JETVIDEO_ROLE + '\n\n' + system
    if mode != 'subtitles':
        system += f' Reply in the language of the user’s message. If unclear, use {LANGUAGE_NAMES[locale]}.'
    messages = [{'role': 'system', 'content': system}]
    if mode == 'chat':
        for question, answer in history[-2:]:
            messages.append({'role': 'user', 'content': question[:450]})
            messages.append({'role': 'assistant', 'content': answer[:650]})
    messages.append({'role': 'user', 'content': prompt[:MAX_INPUT]})
    return messages


def format_caption_reply(reply: str) -> str:
    tags = {}
    for match in HASHTAG.finditer(reply):
        tag = match.group()
        tags.setdefault(tag.casefold(), tag)
        if len(tags) == 6:
            break
    if not tags:
        return reply
    caption = HASHTAG.sub('', reply).strip()
    tag_line = ' '.join(tags.values())
    return f'{caption}\n\n{tag_line}' if caption else tag_line


class LocalQwen:
    def __init__(self, files: tuple[Path, Path]):
        self.server, self.model = files
        self._lock = Lock()
        self._process: subprocess.Popen | None = None
        self._url = self._key = ''

    def _start(self, cancel: Event) -> tuple[subprocess.Popen, str, str]:
        with self._lock:
            if cancel.is_set():
                raise QwenCancelled()
            if self._process is None or self._process.poll() is not None:
                with socket.socket() as sock:
                    sock.bind(('127.0.0.1', 0))
                    port = sock.getsockname()[1]
                self._url = f'http://127.0.0.1:{port}'
                self._key = secrets.token_urlsafe(24)
                threads = str(min(4, max(1, (os.cpu_count() or 2) // 2)))
                args = [
                    str(self.server), '--model', str(self.model), '--host', '127.0.0.1', '--port', str(port),
                    '--api-key', self._key, '--offline', '--no-webui', '--no-webui-mcp-proxy',
                    '--ctx-size', '4096', '--parallel', '1', '--cache-ram', '0', '--threads', threads,
                    '--threads-batch', threads, '--reasoning', 'off', '--reasoning-budget', '0',
                ]
                flags = subprocess.CREATE_NO_WINDOW | subprocess.BELOW_NORMAL_PRIORITY_CLASS if os.name == 'nt' else 0
                self._process = subprocess.Popen(
                    args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                    cwd=self.server.parent, creationflags=flags,
                )
            return self._process, self._url, self._key

    def answer(self, messages: list[dict[str, str]], cancel: Event, on_delta) -> str:
        try:
            process, url, key = self._start(cancel)
            with requests.Session() as client:
                client.trust_env = False
                client.headers['Authorization'] = f'Bearer {key}'
                deadline = time.monotonic() + 45
                while time.monotonic() < deadline:
                    if cancel.is_set():
                        raise QwenCancelled()
                    if process.poll() is not None:
                        raise QwenError(tr('Не удалось запустить локальную модель Qwen.'))
                    try:
                        with client.get(url + '/health', timeout=0.6, allow_redirects=False) as response:
                            if response.status_code == 200:
                                break
                    except requests.RequestException:
                        pass
                    cancel.wait(0.15)
                else:
                    raise QwenError(tr('Загрузка модели Qwen заняла слишком много времени.'))

                request = {
                    'messages': messages, 'stream': True, 'max_tokens': 640, 'temperature': 0.1,
                    'chat_template_kwargs': {'enable_thinking': False},
                }
                chunks = []
                completed = False
                with client.post(url + '/v1/chat/completions', json=request, stream=True,
                                 timeout=(3, 90), allow_redirects=False) as response:
                    response.raise_for_status()
                    response.encoding = 'utf-8'
                    for line in response.iter_lines(chunk_size=64, decode_unicode=True):
                        if cancel.is_set():
                            raise QwenCancelled()
                        if not line.startswith('data:'):
                            continue
                        data = line.removeprefix('data:').strip()
                        if data == '[DONE]':
                            completed = True
                            break
                        choices = json.loads(data).get('choices') or []
                        content = choices[0].get('delta', {}).get('content') if choices else None
                        if isinstance(content, str) and content:
                            chunks.append(content)
                            on_delta(content)
                if cancel.is_set():
                    raise QwenCancelled()
                if not completed:
                    raise QwenError(tr('Связь с локальной моделью Qwen прервалась.'))
                result = ''.join(chunks).strip()
                if not result:
                    raise QwenError(tr('Qwen вернула пустой ответ.'))
                return result
        except (OSError, requests.RequestException, ValueError) as exc:
            self.close()
            if cancel.is_set():
                raise QwenCancelled() from None
            raise QwenError(tr('Связь с локальной моделью Qwen прервалась.')) from exc
        except QwenError:
            self.close()
            raise

    def close(self) -> None:
        with self._lock:
            process, self._process = self._process, None
        if process is not None and process.poll() is None:
            try:
                process.terminate()
                process.wait(timeout=1)
            except subprocess.TimeoutExpired:
                process.kill()
            except OSError:
                pass
