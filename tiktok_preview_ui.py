from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from fractions import Fraction
from pathlib import Path
import queue
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
import webbrowser

from PIL import Image, ImageTk

from app_info import APP_NAME, resolve_video_tools
from bot import parse_dt
from credential_store import CredentialError, load_tiktok_settings
from i18n import tr
from process_lock import WorkspaceBusy
from publisher_colors import BG, BORDER, FG, FONT, GREEN, INPUT_BG, MUTED, PANEL, RED
from publisher_ui import data_home, find_workspace
from subtitles import frame_at
from tiktok_auth import TikTokAuthError, TikTokDesktopAuth
from tiktok_buffer import BufferAccount, BufferPublishError, fetch_buffer_status, list_buffer_accounts, publish_buffer_video
from tiktok_direct import CreatorInfo, PostOptions, TikTokClient, TikTokError, validate_post_options
from ui_widgets import RoundedFrame, rounded_button, switch_button
from video_ad_inserter_core import probe_media
from video_preview import VideoPreview


PRIVACY_NAMES = {
    'PUBLIC_TO_EVERYONE': 'Публичное',
    'MUTUAL_FOLLOW_FRIENDS': 'Для друзей',
    'FOLLOWER_OF_CREATOR': 'Подписчики',
    'SELF_ONLY': 'Только я',
}
BUFFER_VISIBILITY = ('PUBLIC_TO_EVERYONE', 'MUTUAL_FOLLOW_FRIENDS', 'SELF_ONLY')
FINAL_STATUSES = {'PUBLISH_COMPLETE', 'FAILED', 'SEND_TO_USER_INBOX'}
DEMO_CREATOR = CreatorInfo(
    nickname='JetVideo Demo', username='jetvideo_demo', avatar_url='',
    privacy_options=('PUBLIC_TO_EVERYONE', 'MUTUAL_FOLLOW_FRIENDS', 'SELF_ONLY'),
    comment_disabled=False, duet_disabled=False, stitch_disabled=False, max_duration_seconds=600,
)


@dataclass(frozen=True)
class PublishTarget:
    route: str
    label: str
    account: BufferAccount | None = None

    @property
    def key(self):
        return (self.route, self.account.organization_id, self.account.channel_id) if self.account else (self.route,)


def mmss(seconds):
    m, s = divmod(max(0, int(seconds)), 60)
    return f'{m:02}:{s:02}'


def signature(path):
    info = path.stat()
    return info.st_size, info.st_mtime_ns


def local_schedule(date_text, time_text):
    for date_format in ('%d.%m.%Y', '%Y-%m-%d'):
        try:
            wall_time = datetime.strptime(f'{date_text.strip()} {time_text.strip()}', f'{date_format} %H:%M')
            break
        except ValueError:
            continue
    else:
        raise ValueError('Введи дату в формате ДД.ММ.ГГГГ и время в формате ЧЧ:ММ.') from None
    choices = set()
    try:
        for fold in (0, 1):
            candidate = wall_time.replace(fold=fold).astimezone(timezone.utc)
            if candidate.astimezone().replace(tzinfo=None) == wall_time:
                choices.add(candidate)
    except (OSError, OverflowError, ValueError):
        raise ValueError('Выбери дату и время в будущем.') from None
    if len(choices) != 1:
        raise ValueError('Выбери другое время. Этот час попадает на перевод часов.')
    due_at = choices.pop()
    if due_at <= datetime.now(timezone.utc):
        raise ValueError('Выбери дату и время в будущем.')
    return due_at


class TikTokPreview:
    def __init__(self, root, edit_video, initial):
        self.root = root
        self.edit_video = edit_video
        self.window = tk.Toplevel(root, bg=BG)
        self.window.withdraw()
        self.window.title(tr('Опубликовать в TikTok'))
        self.window.transient(root)
        self.window.geometry(f'{min(975, root.winfo_screenwidth() - 70)}x{min(735, root.winfo_screenheight() - 85)}')
        self.window.minsize(780, 620)
        self.window.protocol('WM_DELETE_WINDOW', self.hide)
        self.window.bind('<Escape>', lambda _event: self.hide())
        self.messages = queue.Queue()
        self.busy = False
        self.worker_generation = 0
        self.status_attempts = 0
        self.status_timer = None
        self.ticker = None
        self.playback = None
        self.frame = None
        self.photo = None
        self.position = 0.0
        self.cover_ms = None
        self.path = None
        self.info = None
        self.file_signature = None
        self.ffmpeg = ''
        self.frame_size = None
        self.auth = None
        self.session = None
        self.direct_creator = None
        self.publish_id = None
        self.send_locked = False
        self.buffer_accounts = ()
        self.targets = ()
        self.target = None
        self.buffer_credentials = None
        self.buffer_refreshing = False
        self.auto_refresh_buffer = True
        self.target_chosen = False
        self.last_buffer_post = None
        self.buffer_attempt = None
        self.file_var = tk.StringVar(self.window, tr('Выбери видео'))
        self.time_var = tk.StringVar(self.window, '00:00 / 00:00')
        self.cover_var = tk.StringVar(self.window, tr('Обложку выберет TikTok'))
        self.buffer_hint = tk.StringVar(self.window)
        self.status = tk.StringVar(self.window)
        self.privacy = tk.StringVar(self.window)
        suggested = datetime.now() + timedelta(minutes=15)
        self.schedule_custom = tk.BooleanVar(self.window)
        self.schedule_date = tk.StringVar(self.window, suggested.strftime('%d.%m.%Y'))
        self.schedule_time = tk.StringVar(self.window, suggested.strftime('%H:%M'))
        self.comment = tk.BooleanVar(self.window)
        self.duet = tk.BooleanVar(self.window)
        self.stitch = tk.BooleanVar(self.window)
        self.aigc = tk.BooleanVar(self.window)
        self.disclosure = tk.BooleanVar(self.window)
        self.brand_organic = tk.BooleanVar(self.window)
        self.brand_content = tk.BooleanVar(self.window)
        self._build()
        self._rebuild_targets(('demo',))
        self._note('Деморежим. Видео никуда не отправляется.')
        if initial and initial.is_file():
            self.load(initial)
        self._tick()

    def _label(self, parent, text='', *, variable=None, muted=False, size=10, bold=False):
        attr = {'textvariable': variable} if variable else {'text': tr(text)}
        return tk.Label(parent, **attr, bg=PANEL, fg=MUTED if muted else FG, anchor='w',
                        justify='left', font=(FONT, size, 'bold' if bold else 'normal'))

    def _button(self, parent, text, command, *, primary=False):
        return rounded_button(parent, tr(text), command, 'primary' if primary else 'normal', size=9, compact=True)

    def _build(self):
        body = tk.Frame(self.window, bg=BG)
        body.pack(fill='both', expand=True, padx=16, pady=14)
        body.rowconfigure(0, weight=1)
        body.columnconfigure(0, weight=1, minsize=355)
        body.columnconfigure(1, weight=0, minsize=373)
        video = RoundedFrame(body, padx=12, pady=10, radius=13)
        video.grid(row=0, column=0, sticky='nsew', padx=(0, 10))
        details = RoundedFrame(body, padx=14, pady=10, radius=13)
        details.grid(row=0, column=1, sticky='nsew')
        self._label(video, 'Предпросмотр ролика', size=13, bold=True).pack(anchor='w')
        self.file_label = self._label(video, variable=self.file_var, muted=True)
        self.file_label.configure(wraplength=335)
        self.file_label.pack(fill='x', pady=(3, 6))
        self.canvas = tk.Canvas(video, background=INPUT_BG, width=320, height=215, highlightthickness=0)
        self.canvas.pack(fill='both', expand=True)
        self.canvas_image = self.canvas.create_image(0, 0, anchor='center')
        self.canvas.bind('<Configure>', lambda _event: self._paint())
        self.slider = ttk.Scale(video, from_=0, to=1, orient='horizontal', state='disabled')
        self.slider.pack(fill='x', pady=(7, 1))
        self.slider.bind('<ButtonPress-1>', self._drag_start, add='+')
        self.slider.bind('<ButtonRelease-1>', self._seek, add='+')
        self.slider.bind('<KeyRelease>', self._seek, add='+')
        self._label(video, variable=self.time_var, muted=True).pack(anchor='w', pady=(0, 5))
        media_actions = tk.Frame(video, bg=PANEL)
        media_actions.pack(fill='x')
        self.choose_button = self._button(media_actions, 'Выбрать видео', self.choose)
        self.play_button = self._button(media_actions, 'Воспроизвести', self.toggle_playback)
        self.edit_button = self._button(media_actions, 'В монтаж', self.go_edit)
        for button in (self.choose_button, self.play_button, self.edit_button):
            button.pack(side='left', padx=(0, 4))
        cover = tk.Frame(video, bg=PANEL)
        cover.pack(fill='x', pady=(7, 0))
        self.cover_button = self._button(cover, 'Этот кадр на обложку', self.choose_cover)
        self.cover_button.pack(side='left', padx=(0, 8))
        self._label(cover, variable=self.cover_var, muted=True).pack(side='left', fill='x', expand=True)
        self._label(details, 'Настройки публикации', size=13, bold=True).pack(anchor='w')
        self._label(details, 'Аккаунт TikTok').pack(anchor='w', pady=(5, 2))
        self.target_box = ttk.Combobox(details, state='readonly', width=30)
        self.target_box.pack(fill='x')
        self.target_box.bind('<<ComboboxSelected>>', self._choose_target)
        profile = tk.Frame(details, bg=PANEL)
        profile.pack(fill='x', pady=(4, 7))
        self.refresh_button = self._button(profile, 'Обновить Buffer', self.refresh_buffer)
        self.refresh_button.pack(side='left')
        self.connect_button = self._button(profile, 'Подключить напрямую', self.connect)
        self.connect_button.pack(side='right')
        self._label(details, 'Подпись и хэштеги').pack(anchor='w')
        self.caption = tk.Text(details, bg=INPUT_BG, fg=FG, insertbackground=FG, font=(FONT, 10),
                               width=35, height=4, wrap='word', relief='flat', padx=8, pady=6,
                               highlightthickness=1, highlightbackground=BORDER)
        self.caption.pack(fill='x', pady=(3, 7))
        self.route_hint = self._label(details, variable=self.buffer_hint, muted=True)
        self.route_hint.configure(wraplength=329)
        self.route_hint.pack(fill='x')
        self.privacy_fields = tk.Frame(details, bg=PANEL)
        self._label(self.privacy_fields, 'Кто увидит публикацию').pack(anchor='w')
        self.privacy_box = ttk.Combobox(self.privacy_fields, textvariable=self.privacy, state='readonly', width=29)
        self.privacy_box.pack(fill='x', pady=(3, 6))
        self.privacy_box.bind('<<ComboboxSelected>>', self._visibility_changed)
        self.schedule_fields = tk.Frame(details, bg=PANEL)
        self._label(self.schedule_fields, 'Когда публиковать', bold=True).pack(anchor='w')
        switch_button(self.schedule_fields, tr('Указать дату и время'), self.schedule_custom,
                      self._toggle_schedule).pack(anchor='w')
        self.date_time_row = tk.Frame(self.schedule_fields, bg=PANEL)
        for label, variable, width in (('Дата (ДД.ММ.ГГГГ)', self.schedule_date, 12),
                                       ('Время (ЧЧ:ММ)', self.schedule_time, 8)):
            field = tk.Frame(self.date_time_row, bg=PANEL)
            field.pack(side='left', padx=(0, 12), pady=2)
            self._label(field, label, muted=True, size=9).pack(anchor='w')
            ttk.Entry(field, textvariable=variable, width=width).pack(anchor='w')
        self.schedule_hint = self._label(self.schedule_fields, 'Через 3 минуты после загрузки', muted=True, size=9)
        self.schedule_hint.pack(anchor='w', pady=(2, 6))
        self.direct_fields = tk.Frame(details, bg=PANEL)
        self.interactions = []
        for var, label in ((self.comment, 'Разрешить комментарии'), (self.duet, 'Разрешить дуэты'),
                           (self.stitch, 'Разрешить Stitch'), (self.aigc, 'Видео создано с помощью ИИ')):
            item = switch_button(self.direct_fields, tr(label), var)
            item.pack(anchor='w')
            self.interactions.append(item)
        switch_button(self.direct_fields, tr('Коммерческий контент'), self.disclosure,
                      self._toggle_disclosure).pack(anchor='w')
        self.disclosure_options = tk.Frame(self.direct_fields, bg=PANEL)
        for var, label in ((self.brand_organic, 'Продвижение своего бренда'),
                           (self.brand_content, 'Платное партнёрство')):
            switch_button(self.disclosure_options, tr(label), var).pack(anchor='w', padx=(15, 0))
        self.music_button = self._button(self.direct_fields, 'Правила музыки TikTok', self.open_music_terms)
        self.music_button.pack(anchor='w', pady=(4, 0))
        footer = tk.Frame(self.window, bg=BG)
        footer.pack(fill='x', padx=16, pady=(0, 12))
        self.status_label = tk.Label(footer, textvariable=self.status, bg=BG, fg=MUTED, font=(FONT, 10),
                                     justify='left', anchor='w', wraplength=460)
        self.status_label.pack(side='left', fill='x', expand=True)
        self.send_button = self._button(footer, 'Демо отправки', self.send, primary=True)
        self.send_button.pack(side='right', padx=(5, 0))
        self.status_button = self._button(footer, 'Проверить статус', self.check_status)
        self.status_button.pack(side='right')

    def _note(self, message, *args, color=MUTED):
        self.status.set(tr(message).format(*args))
        self.status_label.configure(fg=color)

    def _use_creator(self, creator):
        self.creator = creator
        self._set_visibility(creator.privacy_options)
        for var in (self.comment, self.duet, self.stitch, self.aigc, self.disclosure):
            var.set(False)
        self._toggle_disclosure()
        for item, disabled in zip(self.interactions, (creator.comment_disabled, creator.duet_disabled, creator.stitch_disabled)):
            item.configure(state='disabled' if disabled else 'normal')

    def _set_visibility(self, choices):
        self.privacy_options = tuple(value for value in choices if value in PRIVACY_NAMES)
        self.privacy_box.configure(values=[tr(PRIVACY_NAMES[value]) for value in self.privacy_options])
        self.privacy.set('')

    def _visibility(self):
        index = self.privacy_box.current()
        return self.privacy_options[index] if index >= 0 else None

    def _toggle_schedule(self):
        if self.schedule_custom.get():
            self.date_time_row.pack(anchor='w', before=self.schedule_hint)
            self.schedule_hint.configure(text=tr('Местное время компьютера'))
        else:
            self.date_time_row.pack_forget()
            self.schedule_hint.configure(text=tr('Через 3 минуты после загрузки'))

    def _visibility_changed(self, _event=None):
        route = self.target.route if self.target else None
        visibility = self._visibility() if route else None
        if route == 'buffer' and visibility in {'MUTUAL_FOLLOW_FRIENDS', 'SELF_ONLY'}:
            self.buffer_hint.set(tr('Buffer пришлёт напоминание. Видимость выбери в TikTok перед публикацией.'))
            self.send_button.configure(text=tr('Запланировать напоминание'))
        elif route == 'buffer':
            self.buffer_hint.set(tr('Buffer разместит ролик в расписании выбранного канала.'))
            self.send_button.configure(text=tr('Запланировать в Buffer'))
        else:
            hint = {'direct': 'TikTok обработает ролик сразу после отправки.',
                    'demo': 'Демо имитирует публикацию без отправки файла.'}
            self.buffer_hint.set(tr(hint.get(route, 'Выбери аккаунт, на который должен уйти ролик.')))
            self.send_button.configure(text=tr({'direct': 'Отправить в TikTok', 'demo': 'Демо отправки'}.get(route, 'Выбери аккаунт')))

    def _rebuild_targets(self, selected):
        labels = [f'@{item.username.lstrip("@")} · Buffer · {item.organization_name}' for item in self.buffer_accounts]
        counts = Counter(labels)
        targets = [PublishTarget('buffer', f'{label} [{index}]' if counts[label] > 1 else label, item)
                   for index, (item, label) in enumerate(zip(self.buffer_accounts, labels), 1)]
        if self.direct_creator:
            name = f'{self.direct_creator.nickname} · ' if self.direct_creator.nickname else ''
            targets.append(PublishTarget('direct', name + tr('@{0} · Напрямую').format(self.direct_creator.username)))
        targets.append(PublishTarget('demo', tr('Демоаккаунт')))
        self.targets = tuple(targets)
        self.target_box.configure(values=[item.label for item in self.targets])
        index = next((index for index, item in enumerate(self.targets) if item.key == selected), -1)
        if index < 0:
            self.target_box.set('')
        else:
            self.target_box.current(index)
        self._choose_target(manual=False)

    def _choose_target(self, _event=None, *, manual=True):
        previous = self.target
        index = self.target_box.current()
        self.target = self.targets[index] if index >= 0 else None
        if manual:
            self.target_chosen = True
        route = self.target.route if self.target else None
        for field in (self.privacy_fields, self.schedule_fields, self.direct_fields):
            field.pack_forget()
        if route:
            self.privacy_fields.pack(fill='x')
        if route in {'buffer', 'demo'}:
            self.schedule_fields.pack(fill='x', pady=(0, 3))
        if route == 'buffer':
            if previous is None or previous.key != self.target.key:
                self._set_visibility(BUFFER_VISIBILITY)
        elif route in {'demo', 'direct'}:
            if previous is None or previous.route != route:
                self._use_creator(self.direct_creator if route == 'direct' else DEMO_CREATOR)
            if route == 'direct':
                self.direct_fields.pack(fill='x')
        self._visibility_changed()
        self.connect_button.configure(text=tr('Отключить TikTok' if self.session else 'Подключить напрямую'))
        self._update_buttons()

    def _update_buttons(self):
        available = self.info is not None and not self.busy
        for button in (self.play_button, self.edit_button, self.cover_button):
            button.configure(state='normal' if available else 'disabled')
        self.slider.configure(state='normal' if available else 'disabled')
        status_pending = bool(self.send_locked and self.publish_id)
        for button in (self.choose_button, self.connect_button):
            button.configure(state='disabled' if self.busy or status_pending else 'normal')
        self.target_box.configure(state='disabled' if self.busy or status_pending else 'readonly')
        self.refresh_button.configure(state='disabled' if self.busy or status_pending or self.buffer_refreshing else 'normal')
        self.send_button.configure(state='normal' if available and self.target and not self.send_locked else 'disabled')
        route = self.target.route if self.target else None
        can_check = (route == 'direct' and self.session and self.publish_id
                     or route == 'buffer' and self.last_buffer_post)
        self.status_button.configure(state='normal' if can_check and not self.busy else 'disabled')

    def _toggle_disclosure(self):
        if self.disclosure.get():
            self.disclosure_options.pack(anchor='w', before=self.music_button)
        else:
            self.disclosure_options.pack_forget()
            self.brand_organic.set(False)
            self.brand_content.set(False)

    def show(self):
        self.window.deiconify()
        self.window.lift()
        self.window.focus_set()
        if self.auto_refresh_buffer:
            self.auto_refresh_buffer = False
            self.refresh_buffer(silent=True)

    def refresh_buffer(self, *, silent=False):
        if (self.busy and not silent) or self.send_locked or self.buffer_refreshing:
            return
        credentials = self._find_credentials()
        if not credentials or not credentials.is_file():
            if not silent:
                self._note('Сохрани ключ Buffer в разделе «Публикации → Подключения».', color=RED)
            return
        self.buffer_refreshing = True
        self._update_buttons()
        self._note('Загружаю TikTok-каналы из Buffer…')

        def fetch():
            try:
                accounts = list_buffer_accounts(credentials)
            except BufferPublishError as exc:
                self.messages.put((None, 'buffer-accounts', (credentials, (), exc)))
            except Exception:
                self.messages.put((None, 'buffer-accounts', (credentials, (), tr('Ошибка подключения к Buffer.'))))
            else:
                self.messages.put((None, 'buffer-accounts', (credentials, accounts, None)))

        threading.Thread(target=fetch, daemon=True, name='jetvideo-buffer-accounts').start()

    @staticmethod
    def _find_credentials():
        try:
            workspace, _, _ = find_workspace(data_home())
        except (OSError, ValueError):
            return None
        return workspace / '.env' if workspace else None

    def _buffer_accounts_loaded(self, credentials, accounts, error):
        self.buffer_refreshing = False
        selected = self.target.key if self.target else None
        if accounts and selected == ('demo',) and not self.target_chosen:
            selected = None
        self.buffer_credentials = credentials
        self.buffer_accounts = accounts
        self._rebuild_targets(selected)
        if self.busy or self.send_locked:
            return
        if error:
            detail = str(error) if isinstance(error, str) else self._buffer_error_message(error)
            self._note('Buffer: {0}', detail, color=RED)
        elif accounts:
            self._note('TikTok-каналы загружены. Выбери аккаунт.', color=GREEN)
        else:
            self._note('В Buffer нет подключённых TikTok-каналов.')

    def hide(self):
        if self.busy:
            self._note('Дождись завершения текущей операции.')
            return
        self.pause()
        self.window.withdraw()

    def dispose(self):
        self.pause()
        if self.ticker is not None:
            self.window.after_cancel(self.ticker)
        if self.status_timer is not None:
            self.window.after_cancel(self.status_timer)

    def _run(self, action, work):
        if self.busy:
            return
        self.busy = True
        self.worker_generation += 1
        token = self.worker_generation
        self._update_buttons()

        def notify(kind, data):
            self.messages.put((token, kind, data))

        def run():
            try:
                notify(action, work(notify))
            except Exception as exc:
                notify('error', (action, exc))

        threading.Thread(target=run, daemon=True, name=f'jetvideo-tiktok-{action}').start()

    def _tick(self):
        self.ticker = self.window.after(33, self._tick)
        while True:
            try:
                token, kind, data = self.messages.get_nowait()
            except queue.Empty:
                break
            if kind == 'buffer-accounts':
                self._buffer_accounts_loaded(*data)
                continue
            if token != self.worker_generation:
                continue
            if kind == 'progress':
                current, total = data
                self._note('Загрузка видео… {0}%', current * 100 // total)
                continue
            if kind == 'initialized':
                self.publish_id = data
                continue
            if kind == 'buffer-progress':
                self._note('Загружаю видео в R2…' if data == 'uploading' else 'Добавляю ролик в расписание Buffer…')
                continue
            self.busy = False
            self._handle_result(kind, data)
            self._update_buttons()
        if self.playback:
            position, image = self.playback.poll()
            self._set_position(position)
            if image:
                self.frame = image
                self._paint()
            if self.playback.error:
                self.pause()
                self._note('Не удалось воспроизвести видео.', color=RED)
            elif position >= self.info.duration:
                self.pause()

    def _handle_result(self, kind, data):
        if kind == 'video':
            self.path, self.ffmpeg, self.info, self.frame, self.file_signature = data
            self.frame_size = self.frame.size
            self.cover_ms = None
            self.cover_var.set(tr('Обложку выберет TikTok'))
            self.slider.configure(to=self.info.duration)
            self._set_position(0)
            self.file_var.set(self.path.name)
            self.send_locked = False
            self.publish_id = None
            self._paint()
            self._note('Видео готово к предпросмотру.')
        elif kind == 'frame':
            self.frame = data
            self._paint()
        elif kind == 'connect':
            self.auth, self.session, self.direct_creator = data
            self._rebuild_targets(('direct',))
            self._note('TikTok подключён.', color=GREEN)
        elif kind == 'disconnect':
            self.auth = self.session = None
            self.direct_creator = None
            self.publish_id = None
            self.send_locked = False
            self._rebuild_targets(self.target.key if self.target and self.target.route != 'direct' else None)
            self._note('Прямое подключение TikTok отключено. Выбери аккаунт.')
        elif kind == 'demo':
            self._note('Демо: отправка и публикация смоделированы. Файл остался на компьютере.', color=GREEN)
        elif kind == 'send':
            self.publish_id = data
            self.status_attempts = 0
            self._note('Видео загружено. TikTok обрабатывает публикацию.')
            self._schedule_status()
        elif kind == 'status':
            self._apply_status(data)
        elif kind == 'buffer-send':
            credentials, account, scheduling_type, result = data
            self.last_buffer_post = (credentials, account, result.scheduling_type or scheduling_type, result.post_id)
            self.buffer_attempt = None
            self.send_locked = False
            self._apply_buffer_status(account, scheduling_type, result)
        elif kind == 'buffer-status':
            self._apply_buffer_status(*data)
        elif kind == 'error':
            self._show_error(*data)

    def _show_error(self, action, error):
        if isinstance(error, BufferPublishError):
            if action == 'buffer-send':
                self.send_locked = False
                if self.buffer_attempt and error.post_id:
                    self.last_buffer_post = (*self.buffer_attempt, error.post_id)
                self.buffer_attempt = None
            self._note('Buffer: {0}', self._buffer_error_message(error), color=RED)
        elif isinstance(error, TikTokError):
            code = getattr(error, 'code', '')
            if action == 'send':
                self.publish_id = self.publish_id or getattr(error, 'publish_id', None)
                unknown = getattr(error, 'outcome_unknown', False)
                self.send_locked = bool(self.publish_id or unknown)
                if unknown and not self.publish_id:
                    self._note('TikTok не подтвердил отправку. Сначала проверь аккаунт.', color=RED)
                    return
            self._note('TikTok: {0}', str(error) if not code else f'{error} ({code})', color=RED)
        elif isinstance(error, TikTokAuthError):
            if action == 'send':
                self.send_locked = bool(self.publish_id)
            self._note('TikTok: {0}', str(error), color=RED)
        elif isinstance(error, (OSError, ValueError)) and action in {'demo', 'send', 'buffer-send'}:
            if action in {'send', 'buffer-send'}:
                self.send_locked = False
            self._note('Файл изменился. Выбери его повторно.', color=RED)
        else:
            if action == 'send':
                self.send_locked = bool(self.publish_id)
            elif action == 'buffer-send':
                self.send_locked = False
            self._note('Не удалось выполнить операцию.', color=RED)

    @staticmethod
    def _buffer_error_message(error):
        if error.outcome_unknown:
            return tr('Результат отправки неизвестен. Перед повторной отправкой проверь очередь в Buffer.')
        return tr(str(error))

    def _paint(self):
        if self.frame is None:
            return
        width, height = self.canvas.winfo_width(), self.canvas.winfo_height()
        if min(width, height) < 2:
            return
        image = self.frame.copy()
        image.thumbnail((width, height), Image.Resampling.BILINEAR)
        self.photo = ImageTk.PhotoImage(image, master=self.canvas)
        self.canvas.coords(self.canvas_image, width // 2, height // 2)
        self.canvas.itemconfigure(self.canvas_image, image=self.photo)

    def choose(self):
        self.pause()
        path = filedialog.askopenfilename(parent=self.window, title=tr('Выбери готовый ролик'),
                                          filetypes=[(tr('Видео TikTok'), '*.mp4 *.mov *.webm')])
        if path:
            self.load(Path(path))

    def load(self, path):
        self.pause()
        tools = resolve_video_tools()
        if not tools:
            self._note('FFmpeg и FFprobe не найдены.', color=RED)
            return
        self._note('Открываю видео…')
        ffmpeg, ffprobe = tools

        def read_video(_notify):
            original = signature(path)
            info = probe_media(ffprobe, str(path))
            frame = frame_at(ffmpeg, path, 0)
            if info.duration <= 0 or frame is None or original != signature(path):
                raise ValueError()
            return path, ffmpeg, info, frame, original

        self._run('video', read_video)

    def _set_position(self, value):
        self.position = value
        self.slider.set(value)
        self.time_var.set(f'{mmss(value)} / {mmss(self.info.duration)}')

    def _drag_start(self, _event):
        self.pause()
        self.slider.focus_set()

    def _seek(self, _event=None):
        if self.busy or not self.info:
            return
        position = min(float(self.slider.get()), max(0.0, self.info.duration - 0.07))
        self.pause()
        self._set_position(position)
        ffmpeg, path = self.ffmpeg, self.path
        self._run('frame', lambda _notify: frame_at(ffmpeg, path, position))

    def toggle_playback(self):
        if self.playback:
            self.pause()
            return
        if self.position >= self.info.duration - 0.05:
            self._set_position(0)
        self.playback = VideoPreview(self.ffmpeg, self.path, self.position, self.info.duration,
                                     self.frame_size, float(Fraction(self.info.fps)), self.info.has_audio)
        self.play_button.configure(text=tr('Пауза'))

    def pause(self):
        if self.playback:
            self.playback.close()
            self.playback = None
            self.play_button.configure(text=tr('Воспроизвести'))

    def go_edit(self):
        self.pause()
        if self.edit_video(self.path):
            self.hide()
        else:
            self._note('Дождись окончания монтажа.')

    def choose_cover(self):
        self.pause()
        self.cover_ms = min(round(self.position * 1000), max(0, int(self.info.duration * 1000) - 1))
        self.cover_var.set(tr('Обложка на {0}').format(mmss(self.cover_ms / 1000)))

    def connect(self):
        self.pause()
        if self.session:
            auth, session = self.auth, self.session
            self._run('disconnect', lambda _notify: auth.disconnect(session))
            return
        config = data_home() / 'tiktok-preview.json'
        try:
            settings = load_tiktok_settings(config)
            auth = TikTokDesktopAuth(settings['backend_url'], settings['client_key'],
                                     settings['backend_access_key'], int(settings.get('redirect_port', 8765)))
        except FileNotFoundError:
            messagebox.showinfo(APP_NAME, tr('Для входа нужны настройки TikTok Sandbox и сервер авторизации. См. TIKTOK_PREVIEW.ru.md.'),
                                parent=self.window)
            return
        except (CredentialError, WorkspaceBusy) as exc:
            self._note(str(exc), color=RED)
            return
        except (OSError, ValueError, KeyError, TypeError, TikTokAuthError):
            self._note('Проверь настройки авторизации TikTok.', color=RED)
            return
        self._note('Подтверди вход в TikTok в браузере.')

        def authorize(_notify):
            session = auth.connect()
            try:
                creator = TikTokClient(session.access_token).query_creator_info()
            except Exception:
                try:
                    auth.disconnect(session)
                except TikTokAuthError:
                    pass
                raise
            return auth, session, creator

        self._run('connect', authorize)

    def _options(self):
        visibility = self._visibility()
        if not visibility:
            self._note('Выбери видимость публикации.', color=RED)
            self.privacy_box.focus_set()
            return None
        if self.disclosure.get() and not (self.brand_organic.get() or self.brand_content.get()):
            self._note('Выбери тип коммерческого контента.', color=RED)
            return None
        options = PostOptions(
            title=self.caption.get('1.0', 'end-1c'), privacy_level=visibility,
            duration_seconds=self.info.duration, allow_comment=self.comment.get(), allow_duet=self.duet.get(),
            allow_stitch=self.stitch.get(), brand_content=self.brand_content.get(), brand_organic=self.brand_organic.get(),
            cover_timestamp_ms=self.cover_ms, is_aigc=self.aigc.get(),
            expected_creator_username=self.creator.username,
        )
        try:
            validate_post_options(options, self.creator)
        except (ValueError, TikTokError) as exc:
            self._note('Проверь настройки публикации: {0}', str(exc), color=RED)
            return None
        return options

    def _scheduled_time(self):
        if self.schedule_custom.get():
            return local_schedule(self.schedule_date.get(), self.schedule_time.get())
        return None

    @staticmethod
    def _time_text(due_at):
        if not due_at:
            return tr('Через 3 минуты после загрузки')
        local = due_at.astimezone()
        return local.strftime('%d.%m.%Y %H:%M (UTC%z)')

    def send(self):
        if self.busy or self.send_locked or not self.info or not self.target:
            return
        self.pause()
        if self.target.route == 'buffer':
            self._send_via_buffer(self.target.account)
            return
        options = self._options()
        if options is None:
            return
        path, expected = self.path, self.file_signature
        direct = self.target.route == 'direct'
        if direct:
            consent = tr('Отправить «{0}» в TikTok на аккаунт @{1}?').format(path.name, self.creator.username)
            consent += '\n' + tr('Видимость — {0}.').format(tr(PRIVACY_NAMES[options.privacy_level]))
            consent += '\n\n' + tr('Публикуя ролик, ты соглашаешься с правилами использования музыки TikTok.')
            if options.brand_content:
                consent += '\n' + tr('Для партнёрства действуют правила брендированного контента TikTok.')
        else:
            try:
                due_at = self._scheduled_time()
            except ValueError as exc:
                self._note(str(exc), color=RED)
                return
            consent = tr('Смоделировать отправку «{0}»? Файл останется на компьютере.').format(path.name)
            consent += '\n\n' + tr('Видимость — {0}. Время — {1}.').format(
                tr(PRIVACY_NAMES[options.privacy_level]), self._time_text(due_at))
        if not messagebox.askyesno(tr('Подтверждение отправки'), consent, parent=self.window):
            return
        self._note('Подготовка к отправке…')
        if not direct:
            def demo(_notify):
                if signature(path) != expected:
                    raise ValueError()
                return True

            self._run('demo', demo)
            return
        self.send_locked = True

        def upload(notify):
            if signature(path) != expected:
                raise ValueError()
            return self._client().upload_video(path, options, confirmed=True,
                                               on_progress=lambda done, total: notify('progress', (done, total)),
                                               on_initialized=lambda publish_id: notify('initialized', publish_id))

        self._run('send', upload)

    def _send_via_buffer(self, account):
        credentials = self.buffer_credentials
        if not credentials or self._find_credentials() != credentials:
            self._note('Рабочая папка изменилась. Обнови список каналов Buffer.', color=RED)
            return
        visibility = self._visibility()
        if not visibility:
            self._note('Выбери видимость публикации.', color=RED)
            self.privacy_box.focus_set()
            return
        try:
            due_at = self._scheduled_time()
        except ValueError as exc:
            self._note(str(exc), color=RED)
            return
        scheduling_type = 'automatic' if visibility == 'PUBLIC_TO_EVERYONE' else 'notification'
        path, expected = self.path, self.file_signature
        title = self.caption.get('1.0', 'end-1c')
        cover_ms = self.cover_ms
        if scheduling_type == 'notification':
            message = 'Запланировать напоминание для «{0}» на аккаунте @{1} в организации «{2}»?'
            privacy_note = tr('При напоминании открой TikTok, выбери «{0}» и подтверди публикацию.').format(tr(PRIVACY_NAMES[visibility]))
        else:
            message = 'Запланировать «{0}» через Buffer для @{1} в организации «{2}»?'
            privacy_note = tr('Buffer поставит ролик на автоматическую публикацию с обычной видимостью аккаунта.')
        consent = tr(message).format(path.name, account.username.lstrip('@'), account.organization_name)
        consent += '\n\n' + tr('Время — {0}.').format(self._time_text(due_at)) + '\n' + privacy_note
        consent += '\n' + tr('JetVideo загрузит ролик в Cloudflare R2 для передачи Buffer.')
        if not messagebox.askyesno(tr('Подтверждение отправки'), consent, parent=self.window):
            return
        self._note('Подготовка к отправке…')
        self.send_locked = True
        self.buffer_attempt = (credentials, account, scheduling_type)

        def upload(notify):
            if signature(path) != expected:
                raise ValueError()
            result = publish_buffer_video(credentials, account, path, title=title, thumbnail_ms=cover_ms,
                                          confirmed=True, due_at=due_at, scheduling_type=scheduling_type,
                                          on_progress=lambda stage: notify('buffer-progress', stage))
            return credentials, account, scheduling_type, result

        self._run('buffer-send', upload)

    def _client(self):
        if self.session.expires_at < time.time() + 120:
            self.session = self.auth.refresh(self.session)
        return TikTokClient(self.session.access_token)

    def _schedule_status(self):
        if self.status_attempts < 12 and self.status_timer is None:
            self.status_timer = self.window.after(5000, self._poll_status)

    def _poll_status(self):
        self.status_timer = None
        if self.busy:
            self._schedule_status()
        elif self.send_locked:
            self.check_status()

    def check_status(self):
        if not self.busy and self.target and self.target.route == 'buffer' and self.last_buffer_post:
            credentials, account, scheduling_type, post_id = self.last_buffer_post
            self._run('buffer-status', lambda _notify: (account, scheduling_type, fetch_buffer_status(credentials, account, post_id)))
            return
        if self.busy or not self.session or not self.publish_id:
            return
        if self.status_timer is not None:
            self.window.after_cancel(self.status_timer)
            self.status_timer = None
        publish_id = self.publish_id
        self.status_attempts += 1
        self._run('status', lambda _notify: self._client().fetch_status(publish_id))

    def _apply_buffer_status(self, account, scheduling_type, result):
        username = account.username.lstrip('@')
        reminder = (result.scheduling_type or scheduling_type) == 'notification'
        try:
            scheduled = parse_dt(result.due_at)
        except (ValueError, TypeError):
            scheduled = None
        if reminder and result.notification_status == 'markedAsPublished':
            self._note('Ролик на @{0} отмечен в Buffer как опубликованный вручную.', username, color=GREEN)
        elif reminder and (result.status == 'sent' or result.notification_status == 'notified'):
            self._note('Buffer отправил напоминание для @{0}. Заверши публикацию в TikTok.', username, color=GREEN)
        elif result.status == 'sent':
            self._note('Buffer подтвердил публикацию на @{0}.', username, color=GREEN)
        elif result.status == 'error':
            self._note('Buffer сообщил об ошибке публикации на @{0}.', username, color=RED)
        elif result.status == 'scheduled' and scheduled:
            label = 'Buffer запланировал напоминание для @{0} на {1}.' if reminder else 'Buffer запланировал ролик на @{0} на {1}.'
            self._note(label, username, scheduled.astimezone().strftime('%d.%m.%Y %H:%M'), color=GREEN)
        else:
            self._note('Статус Buffer для @{0} — {1}', username, result.status)

    def _apply_status(self, data):
        if data.status == 'PUBLISH_COMPLETE':
            self._note('TikTok подтвердил публикацию. Для следующего ролика выбери другой файл.', color=GREEN)
        elif data.status == 'FAILED':
            self._note('TikTok отклонил публикацию: {0}', data.fail_reason, color=RED)
        elif data.status == 'SEND_TO_USER_INBOX':
            self._note('TikTok отправил видео во входящие аккаунта.', color=GREEN)
        else:
            self._note('Статус TikTok: {0}', data.status)
            self._schedule_status()
        if data.status in FINAL_STATUSES:
            self.choose_button.configure(state='normal')
            self.send_locked = False
            self.info = None

    @staticmethod
    def open_music_terms():
        webbrowser.open('https://www.tiktok.com/legal/page/global/music-usage-confirmation/en')

