from bisect import bisect_right
from dataclasses import asdict, replace
from fractions import Fraction
from pathlib import Path
import queue
import sys
import threading
import tkinter as tk
from tkinter import colorchooser, filedialog, messagebox, ttk

from PIL import Image, ImageTk

from app_info import APP_NAME
from card_list import CardList
from caption_layout import caption_lines
from editor_ui import ACCENT_LIGHT, BG, BORDER, FG, FONT, MUTED, PANEL, PANEL2, resolve_video_tools
from guide_ui import HelpAssistant, bind_tooltip
from i18n import file_types, language, tr
from local_qwen import qwen_files
from process_lock import WorkspaceBusy, exclusive_workspace
from recovery_files import file_identity, write_checkpoint
from subtitle_draft import DRAFT_SETTINGS, DRAFT_VERSION, load_draft
from subtitle_spelling import find_issues, suggestions
from subtitles import (
    CaptionPainter, Cue, FONTS, LARGE_MODEL_NAME, SMALL_MODEL_NAME, SubtitleStyle, VAD_MODEL_NAME,
    cuda_whisper, cue_at, export_subtitled, frame_at, hold_captions, read_srt, transcribe, word_starts,
)
from ui_icons import icon
from ui_widgets import RoundedFrame, switch_button
from video_ad_inserter_core import VIDEO_TYPES, parse_time, probe_media
from video_preview import VideoPreview


BASE_MODEL_NAME = 'ggml-base.bin'
MODELS = (
    ('Максимальная точность', LARGE_MODEL_NAME),
    ('Точнее', SMALL_MODEL_NAME),
    ('Быстрее', BASE_MODEL_NAME),
)
LANGUAGES = {'Русский': 'ru', 'Українська': 'uk'}


def _time_label(ms):
    seconds, fraction = divmod(ms, 1000)
    minutes, seconds = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    return f'{hours:02d}:{minutes:02d}:{seconds:02d},{fraction:03d}'


def _whisper_tools():
    folder = Path(sys.executable).resolve().parent if getattr(sys, 'frozen', False) else Path(__file__).resolve().parent
    folder = folder / 'tools' / 'whisper'
    binary = folder / ('whisper-cli.exe' if sys.platform == 'win32' else 'whisper-cli')
    if binary.is_file():
        for _, name in MODELS:
            if (model := folder / name).is_file():
                return binary, model
    return None


class SubtitleEditor:
    def __init__(self, editor):
        self.editor = editor
        width = min(1060, editor.root.winfo_screenwidth() - 48)
        self.top = editor._dialog(tr('Субтитры'), width, 780)
        self.top.protocol('WM_DELETE_WINDOW', self.close)
        self.top.bind('<Escape>', lambda _event: self.close())
        self.top.minsize(640, 490)
        self.source = self.info = self.image = self.ffmpeg = self.result = None
        self.result_step = 0
        self.cues, self.starts = [], []
        self.show_example = True
        self.import_hold_available = False
        self.detected_language = None
        self.spelling_issues = {}
        self.jobs = queue.SimpleQueue()
        self.job_cancel = None
        self.draft_path = editor.pref_file.parent / 'subtitle-recovery' / 'draft.json'
        self.recognition_checkpoint = self.draft_path.with_name('recognition.json')
        self.pending_recognition = self.pending_export = None
        self._draft_lock = None
        self._draft_checked = self._loading_draft = False
        self._draft_timer = self._source_identity = self._text_row = None
        self.preview_request = None
        self.preview_running = False
        self.preview_ticket = 0
        self.playback = None
        self.video_box = None
        self.frame_cache = self.painter_settings = self.caption_cache = None
        self.selected_color, self.selected_accent = '#ffffff', '#ffe15c'
        self.font = tk.StringVar(self.top, 'Noto Sans')
        self.size = tk.StringVar(self.top, '5')
        self.width = tk.StringVar(self.top, '84')
        self.outline = tk.StringVar(self.top, '3')
        self.x = tk.StringVar(self.top, '50')
        self.y = tk.StringVar(self.top, '72')
        self.keyframes = tk.StringVar(self.top, editor.cut_duration.get())
        self.language = tk.StringVar(self.top, tr('Автоопределение'))
        tools = _whisper_tools()
        self.quality = tk.StringVar(self.top, tools[1].name if tools else BASE_MODEL_NAME)
        self.speech_only = tk.BooleanVar(self.top, True)
        self.highlight = tk.BooleanVar(self.top, False)
        self.background = tk.BooleanVar(self.top, False)
        self.local_position = tk.BooleanVar(self.top, False)
        self.time = tk.DoubleVar(self.top, 0)
        self.status = tk.StringVar(self.top, tr('Выбери видео и загрузи SRT или распознай речь.'))
        self.file_label = tk.StringVar(self.top, '')
        self._build(tools)
        self.top.bind('<Destroy>', self._destroyed, add='+')
        self.top.after(100, self._poll)

    def show(self):
        self.editor._show_dialog(self.top)
        self.top.grab_set()
        if not self._draft_checked:
            self._draft_checked = True
            if self._open_draft():
                return
        if self.source is None and len(self.editor.video_files) == 1 and self.job_cancel is None:
            self._load_video(Path(self.editor.video_files[0]))

    def _open_draft(self):
        lock = exclusive_workspace(self.draft_path.parent)
        try:
            lock.__enter__()
        except (OSError, WorkspaceBusy):
            self.status.set(tr('Автосохранение недоступно. Проверь папку данных и другие окна JetVideo.'))
            return False
        self._draft_lock = lock
        if draft := load_draft(self.draft_path):
            source = Path(draft['source']['path'])
            try:
                if file_identity(source) == draft['source']:
                    return self._load_video(source, draft=draft)
            except OSError:
                pass
            self.status.set(tr('Видео из черновика перемещено или изменено. Выбери видео снова.'))
            return True
        return False

    def _schedule_draft(self, *_args):
        if (self._draft_lock is not None and self._source_identity is not None and not self._loading_draft
                and self._draft_timer is None):
            self._draft_timer = self.top.after(650, self.save_draft)

    def _text_modified(self, _event):
        if self.text.edit_modified():
            self.text.edit_modified(False)
            self._schedule_draft()

    def save_draft(self):
        if self._draft_timer is not None:
            self.top.after_cancel(self._draft_timer)
            self._draft_timer = None
        if self._draft_lock is None or self.source is None or self._source_identity is None:
            return False
        try:
            write_checkpoint(self.draft_path, {
                'version': DRAFT_VERSION, 'source': self._source_identity,
                'cues': [asdict(cue) for cue in self.cues], 'time': self.time.get(),
                'selection': self._selected(), 'text': self.text.get('1.0', 'end-1c'),
                'settings': {name: getattr(self, name).get() for name in DRAFT_SETTINGS},
                'language': LANGUAGES.get(self.language.get(), 'auto'), 'detected': self.detected_language,
                'color': self.selected_color, 'accent': self.selected_accent,
                'import_hold': self.import_hold_available, 'show_example': self.show_example,
                'pending_recognition': self.pending_recognition, 'pending_export': self.pending_export,
            })
        except OSError:
            self.status.set(tr('Не удалось сохранить черновик субтитров.'))
            return False
        return True

    def _restore_draft(self, draft):
        self._loading_draft = True
        try:
            for name, value in draft.get('settings', {}).items():
                if name in DRAFT_SETTINGS and type(value) is type(getattr(self, name).get()):
                    getattr(self, name).set(value)
            for field, key in (('selected_color', 'color'), ('selected_accent', 'accent')):
                if key in draft:
                    setattr(self, field, draft[key])
            self._set_language(draft.get('language', 'auto'))
            self.detected_language = draft.get('detected')
            self._load_cues(draft['cues'], imported=draft.get('import_hold') is True)
            self.show_example = draft.get('show_example') is True
            row = draft.get('selection')
            if type(row) is int and 0 <= row < len(self.cues):
                self._select_row(row)
                if isinstance(draft.get('text'), str):
                    self._replace_text(draft['text'])
            timestamp = draft.get('time')
            if type(timestamp) in (int, float) and 0 <= timestamp <= self.info.duration:
                self.time.set(timestamp)
            self.pending_recognition = draft.get('pending_recognition')
            self.pending_export = draft.get('pending_export')
            self.status.set(tr('Черновик субтитров восстановлен.'))
        finally:
            self._loading_draft = False
        self.request_frame()

    def _set_language(self, code):
        label = next((label for label, value in LANGUAGES.items() if value == code), tr('Автоопределение'))
        self.language.set(label)

    def close(self):
        self.pause_playback()
        if self.job_cancel is None:
            self.save_draft()
            if self.top.grab_current() is self.top:
                self.top.grab_release()
            self.top.withdraw()
        else:
            self.job_cancel.set()

    def _destroyed(self, event):
        if event.widget is self.top:
            if self.playback is not None:
                self.playback.close()
            if self._draft_lock is not None:
                self._draft_lock.__exit__(None, None, None)
                self._draft_lock = None

    def _build(self, whisper_tools):
        top = self.top
        editor = self.editor
        header = tk.Frame(top, bg=BG)
        header.pack(fill='x', pady=(0, 8))
        files = tk.Frame(header, bg=BG)
        files.grid(row=0, column=0, sticky='w')
        speech = tk.Frame(header, bg=BG)
        speech.grid(row=0, column=1, sticky='w', padx=(12, 0))
        self.open_button = editor._btn(files, tr('Выбрать видео'), self.select_video, glyph='video', compact=True)
        self.open_button.pack(side='left')
        self.import_button = editor._btn(files, tr('Загрузить SRT'), self.import_srt, glyph='captions', compact=True)
        self.import_button.pack(side='left', padx=(6, 0))
        self.spelling_button = editor._btn(files, tr('Орфография'), self.check_spelling, glyph='check', compact=True)
        self.spelling_button.pack(side='left', padx=(6, 0))
        self.transcribe_button = editor._btn(speech, tr('Распознать речь'), self.auto_captions,
                                             'primary', glyph='captions', compact=True)
        self.transcribe_button.pack(side='left')
        self.transcription_options = editor._menu_button(speech, tr('Параметры субтитров'), (), glyph='settings')
        self.transcription_options.pack(side='left', padx=(6, 0))
        options = self.transcription_options.nametowidget(self.transcription_options['menu'])
        if whisper_tools:
            binary, _ = whisper_tools
            for label, name in MODELS:
                if binary.with_name(name).is_file():
                    options.add_radiobutton(label='Whisper Base' if name == BASE_MODEL_NAME else tr(label),
                                            variable=self.quality, value=name)
            options.add_separator()
        for label in (tr('Автоопределение'), *LANGUAGES):
            options.add_radiobutton(label=label, variable=self.language, value=label)
        if whisper_tools:
            options.add_separator()
            installed = cuda_whisper(binary) is not None
            for label, mode in ((tr('Устройство · Авто'), 'auto'),
                                ('NVIDIA CUDA' if installed else tr('NVIDIA CUDA · не установлено'), 'cuda'),
                                (tr('Процессор (CPU)'), 'cpu')):
                options.add_radiobutton(label=label, variable=editor.whisper_device, value=mode,
                                        state='disabled' if mode == 'cuda' and not installed else 'normal')
        options.add_separator()
        options.add_command(label=tr('Добавить задержку к SRT'), command=self._hold_imported_cues)
        self.hold_option = options.index('end')
        options.add_checkbutton(label=tr('Только речь'), variable=self.speech_only)
        self.options_menu = options

        def reflow_header(event):
            stacked = event.width < files.winfo_reqwidth() + speech.winfo_reqwidth() + 12
            if int(speech.grid_info()['row']) != int(stacked):
                speech.grid_configure(row=int(stacked), column=int(not stacked),
                                      padx=0 if stacked else (12, 0), pady=(5, 0) if stacked else 0)

        header.bind('<Configure>', reflow_header)
        tk.Label(top, textvariable=self.file_label, bg=BG, fg=MUTED, anchor='w').pack(fill='x')
        self.recovery_actions = tk.Frame(top, bg=BG)
        self.resume_recognition_button = editor._btn(self.recovery_actions, tr('Продолжить распознавание'),
                                                     self.resume_recognition, compact=True)
        self.resume_export_button = editor._btn(self.recovery_actions, tr('Продолжить экспорт MP4'),
                                                self.resume_export, compact=True)
        self.resume_recognition_button.pack(side='left')
        self.resume_export_button.pack(side='left', padx=5)

        self.content = content = tk.PanedWindow(top, orient='horizontal', bg=BG, sashwidth=6, bd=0)
        content.pack(fill='both', expand=True, pady=6)
        video = RoundedFrame(content, bg=PANEL, border=BORDER, radius=12)
        rail = RoundedFrame(content, bg=PANEL, border=BORDER, radius=12)
        content.add(video, minsize=250, stretch='always')
        content.add(rail, minsize=330, width=370, stretch='never')
        sidebar = ttk.Notebook(rail, style='Ad.TNotebook')
        sidebar.pack(fill='both', expand=True, padx=8, pady=8)
        phrases = tk.Frame(sidebar, bg=PANEL, padx=6, pady=7)
        controls = tk.Frame(sidebar, bg=PANEL, padx=6, pady=7)
        sidebar.icons = (icon(sidebar, 'captions', ACCENT_LIGHT, 16), icon(sidebar, 'edit', ACCENT_LIGHT, 16))
        sidebar.add(phrases, text=tr('Фразы'), image=sidebar.icons[0], compound='left')
        sidebar.add(controls, text=tr('Оформление'), image=sidebar.icons[1], compound='left')
        self.canvas = tk.Canvas(video, bg='#050811', width=1, height=1, bd=0, highlightthickness=0)
        self.canvas.pack(fill='both', expand=True)
        self.canvas.bind('<Configure>', lambda _event: self.redraw())
        self.canvas.bind('<Button-1>', self.move_caption)
        self.canvas.bind('<B1-Motion>', self.move_caption)
        self.frame_item = self.canvas.create_image(0, 0, anchor='nw')
        self.caption_item = self.canvas.create_image(0, 0, anchor='nw', state='hidden')
        playback_controls = tk.Frame(video, bg=PANEL)
        playback_controls.pack(side='bottom', fill='x', before=self.canvas, padx=8, pady=4)
        self.play_button = editor._btn(playback_controls, tr('Воспроизвести'), self.toggle_playback, glyph='play', compact=True)
        self.pause_icon = icon(self.play_button, 'pause', FG, 16)
        self.play_button.pack(side='left', padx=(0, 6))
        self.seek = tk.Scale(playback_controls, from_=0, to=0, resolution=.001, orient='horizontal',
                             variable=self.time, command=self._slider_changed, bg=PANEL, fg=FG,
                             troughcolor=PANEL2, highlightthickness=0)
        self.seek.pack(side='left', fill='x', expand=True)
        for event in ('<ButtonPress-1>', '<Left>', '<Right>', '<Up>', '<Down>', '<Home>', '<End>'):
            self.seek.bind(event, lambda _event: self.pause_playback(), add='+')

        font_row = tk.Frame(controls, bg=PANEL)
        font_row.pack(fill='x')
        editor._label(font_row, tr('Шрифт')).pack(side='left')
        ttk.Combobox(font_row, textvariable=self.font, values=tuple(FONTS), state='readonly',
                     width=17, style='Ad.TCombobox').pack(side='right')
        for fields in (
            ((tr('Размер, %'), self.size, 1, 12), (tr('Ширина, %'), self.width, 25, 100)),
            (('X, %', self.x, 0, 100), ('Y, %', self.y, 0, 100), (tr('Обводка'), self.outline, 0, 10)),
        ):
            row = tk.Frame(controls, bg=PANEL)
            row.pack(fill='x', pady=(6, 0))
            for label, variable, minimum, maximum in fields:
                editor._label(row, label, 9).pack(side='left', padx=(0, 3))
                ttk.Spinbox(row, textvariable=variable, from_=minimum, to=maximum, width=4,
                            style='Ad.TSpinbox').pack(side='left', padx=(0, 6))
        row = tk.Frame(controls, bg=PANEL)
        row.pack(fill='x', pady=(6, 2))
        self.text_color = editor._btn(row, tr('Цвет текста'), lambda: self.choose_color(False), compact=True)
        self.text_color.pack(side='left')
        self.accent_color = editor._btn(row, tr('Цвет подсветки'), lambda: self.choose_color(True), compact=True)
        self.accent_color.pack(side='left', padx=5)
        for label, setting in (
            (tr('Тёмная плашка'), self.background),
            (tr('Подсвечивать активное слово'), self.highlight),
            (tr('Перемещать только выбранную фразу'), self.local_position),
        ):
            switch_button(controls, label, setting).pack(anchor='w')
        tree_frame = tk.Frame(phrases, bg=PANEL)
        phrases.columnconfigure(0, weight=1)
        phrases.rowconfigure(0, weight=1)
        tree_frame.grid(row=0, column=0, sticky='nsew', pady=(5, 0))
        self.listing = CardList(tree_frame, columns=('time', 'text'), title='text', tags=('time',),
                                title_lines=2, height=3)
        self.listing.pack(side='left', fill='both', expand=True)
        scrollbar = ttk.Scrollbar(tree_frame, orient='vertical', command=self.listing.yview, style='Ad.Vertical.TScrollbar')
        scrollbar.pack(side='right', fill='y')
        self.listing.configure(yscrollcommand=scrollbar.set)
        self.listing.bind('<<TreeviewSelect>>', self.select_cue)
        self.listing.bind('<Delete>', self.delete_cue)
        self.listing.tag_configure('spelling', foreground='#F5C875')
        phrase_actions = tk.Frame(phrases, bg=PANEL)
        phrase_actions.grid(row=1, column=0, sticky='ew', pady=(6, 0))
        self.add_button = editor._btn(phrase_actions, tr('Добавить фразу'), self.add_cue, compact=True)
        self.add_button.pack(side='left')
        self.delete_button = editor._btn(phrase_actions, tr('Удалить фразу'), self.delete_cue, compact=True)
        self.delete_button.pack(side='left', padx=(5, 0))
        self.down_button = editor._btn(phrase_actions, '↓', lambda: self.move_cue(1), compact=True)
        self.down_button.pack(side='right', padx=(4, 0))
        self.up_button = editor._btn(phrase_actions, '↑', lambda: self.move_cue(-1), compact=True)
        self.up_button.pack(side='right')
        bind_tooltip(self.up_button, tr('Переместить фразу выше'))
        bind_tooltip(self.down_button, tr('Переместить фразу ниже'))
        self.timing = editor._label(phrases, '', 9, MUTED, wraplength=305, justify='left', anchor='w')
        self.timing.grid(row=2, column=0, sticky='ew')
        self.text = tk.Text(phrases, height=2, bg=PANEL2, fg=FG, insertbackground=FG, wrap='word',
                            font=(FONT, 10), bd=0, padx=4, pady=3)
        self.text.grid(row=3, column=0, sticky='ew', pady=4)
        self.text.tag_configure('spelling', foreground='#F5C875', underline=True)
        self.text.bind('<Button-3>', self.spelling_menu)
        self.text.bind('<<Modified>>', self._text_modified)
        self.spelling_popup = tk.Menu(self.top, tearoff=False, bg=PANEL2, fg=FG,
                                      activebackground=ACCENT_LIGHT, activeforeground=BG)
        edit_row = tk.Frame(phrases, bg=PANEL)
        edit_row.grid(row=4, column=0, sticky='ew')
        editor._btn(edit_row, tr('Сохранить правку'), self.apply_edit, glyph='check', compact=True).pack(side='left')
        editor._btn(edit_row, tr('Сохранить SRT'), self.save_srt, compact=True).pack(side='right')
        if qwen_files():
            button = editor._btn(edit_row, 'Qwen', self.ask_qwen, compact=True)
            button.pack(side='left', padx=(5, 0))
            bind_tooltip(button, tr('Проверить текст фразы с Qwen'))

        footer = tk.Frame(top, bg=BG)
        footer.pack(side='bottom', fill='x', before=content)
        actions = tk.Frame(footer, bg=BG)
        actions.pack(fill='x', pady=(4, 0))
        export_modes = tk.Frame(actions, bg=BG)
        export_modes.grid(row=0, column=0, sticky='w')
        self.export_button = editor._btn(export_modes, tr('Экспортировать MP4'), self.export, 'primary',
                                         glyph='upload', compact=True)
        self.export_button.pack(side='left')
        self.nvenc_button = editor._btn(export_modes, tr('Экспорт через NVIDIA'),
                                       lambda: self.export(use_nvenc=True), compact=True)
        self.nvenc_button.pack(side='left', padx=(6, 0))
        bind_tooltip(self.nvenc_button, tr('По возможности использует NVDEC и CUDA для наложения субтитров. Без NVENC экспорт идёт на процессоре.'))
        self.cut_button = editor._btn(actions, tr('Передать в нарезку'), self.send_to_cut, glyph='scissors', compact=True)
        self.cut_button.grid(row=0, column=1, sticky='w', padx=6)
        actions.columnconfigure(2, weight=1)
        self.cancel_button = editor._btn(actions, tr('Отмена'), self.close, compact=True)
        self.cancel_button.grid(row=0, column=3, sticky='e')

        def reflow_actions(event):
            required = export_modes.winfo_reqwidth() + self.cut_button.winfo_reqwidth() + self.cancel_button.winfo_reqwidth() + 12
            stacked = event.width < required
            if int(self.cut_button.grid_info()['row']) != int(stacked):
                self.cut_button.grid_configure(row=int(stacked), column=int(not stacked),
                                               padx=0 if stacked else 6, pady=(5, 0) if stacked else 0)

        actions.bind('<Configure>', reflow_actions)

        details = tk.Frame(footer, bg=BG)
        details.pack(fill='x', pady=(5, 0))
        ttk.Entry(details, textvariable=self.keyframes, width=8, style='Ad.TEntry').pack(side='right')
        editor._label(details, tr('Ключевые кадры через'), 9, MUTED, bg=BG).pack(side='right', padx=(10, 6))
        status = editor._label(details, '', 9, MUTED, bg=BG, textvariable=self.status,
                               wraplength=320, anchor='w', justify='left')
        status.pack(side='left', fill='x', expand=True)
        status.bind('<Configure>', lambda event: status.configure(wraplength=max(1, event.width)))
        for variable in (self.language, self.font, self.size, self.width, self.x, self.y,
                         self.outline, self.highlight, self.background):
            variable.trace_add('write', lambda *_: self.redraw())
        self.language.trace_add('write', self._clear_spelling)
        for name in (*DRAFT_SETTINGS, 'language'):
            getattr(self, name).trace_add('write', self._schedule_draft)
        self._set_buttons()

    def _set_buttons(self):
        busy = self.job_cancel is not None
        selected = self._selected()
        for button in (self.open_button, self.import_button, self.transcribe_button, self.export_button,
                       self.nvenc_button, self.transcription_options, self.add_button):
            button.configure(state='disabled' if busy else 'normal')
        self.options_menu.entryconfigure(self.hold_option, state='normal' if self.import_hold_available and not busy else 'disabled')
        for pending, button in ((self.pending_recognition, self.resume_recognition_button),
                                (self.pending_export, self.resume_export_button)):
            if pending and not busy:
                button.pack(side='left', padx=(0, 5))
            else:
                button.pack_forget()
        if not busy and (self.pending_recognition or self.pending_export):
            self.recovery_actions.pack(fill='x', pady=(4, 0), before=self.content)
        else:
            self.recovery_actions.pack_forget()
        self.spelling_button.configure(state='normal' if self.cues and not busy else 'disabled')
        self.delete_button.configure(state='normal' if selected is not None and not busy else 'disabled')
        self.up_button.configure(state='normal' if selected is not None and selected > 0 and not busy else 'disabled')
        self.down_button.configure(state='normal' if selected is not None and selected + 1 < len(self.cues) and not busy else 'disabled')
        self.cut_button.configure(state='normal' if self.result and not busy else 'disabled')
        self.cancel_button.configure(text=tr('Отмена') if busy else tr('Закрыть'))
        self.play_button.configure(state='normal' if self.source and not busy else 'disabled',
                                   text=tr('Пауза') if self.playback is not None else tr('Воспроизвести'),
                                   image=self.pause_icon if self.playback is not None else self.play_button.icon)

    def _start(self, name, function):
        if self.job_cancel is not None:
            return
        self.pause_playback()
        self.job_cancel = threading.Event()
        self.editor.busy = True
        self.editor.cancel_event = self.job_cancel
        self.editor._update_badges()
        self._set_buttons()
        cancel = self.job_cancel

        def run():
            notify = lambda message: self.jobs.put(('progress', message))
            try:
                result = function(cancel, notify)
                self.jobs.put((name, result) if not cancel.is_set() else ('cancelled', None))
            except Exception as exc:
                self.jobs.put(('error', str(exc)))

        threading.Thread(target=run, daemon=True, name='jetvideo-subtitles').start()

    def _poll(self):
        while not self.jobs.empty():
            kind, data = self.jobs.get()
            if kind == 'progress':
                self.status.set(data)
                continue
            if kind == 'frame':
                ticket, image = data
                self.preview_running = False
                if image is not None and ticket == self.preview_ticket:
                    self.image = image
                    self.redraw()
                if self.preview_request is not None:
                    self._read_preview()
                continue
            self.job_cancel = None
            self.editor.busy = False
            self.editor._update_badges()
            if kind in ('open', 'open-transcribe'):
                source, self.ffmpeg, self.info, self.image, identity, draft = data
                if identity != self._source_identity:
                    self.pending_recognition = self.pending_export = None
                self.source, self._source_identity = source, identity
                self.frame_size = self.image.size
                self.result = None
                self.seek.configure(to=self.info.duration)
                self.seek.set(0)
                self.file_label.set(self.source.name)
                self.status.set(tr('Выбери видео и загрузи SRT или распознай речь.'))
                self.redraw()
                if draft is not None and draft['source'] == identity:
                    self._restore_draft(draft)
                self.save_draft()
                if kind == 'open-transcribe':
                    self.auto_captions()
            elif kind == 'cues':
                if data:
                    self.detected_language = None
                    self._load_cues(data, imported=True)
                    self.save_draft()
            elif kind == 'transcribed':
                cues, detected_language, devices = data
                if cues:
                    self.detected_language = detected_language
                    self._load_cues(cues)
                    if devices:
                        self.status.set(self.status.get() + ' · ' + ' → '.join(dict.fromkeys(devices)))
                    self._finish_recognition()
            elif kind == 'spelling':
                self._show_spelling_results(*data)
            elif kind == 'spelling-menu':
                self._show_spelling_menu(*data)
            elif kind == 'export':
                if data:
                    self.result, self.result_step = data
                    self.pending_export = None
                    self.status.set(tr('Готово: ') + self.result.name)
                    self.save_draft()
            elif kind == 'error':
                if self.pending_recognition is not None and data == tr('Речь для субтитров не найдена.'):
                    self._finish_recognition()
                self.status.set(tr('Ошибка обработки.'))
                messagebox.showerror(APP_NAME, data, parent=self.top)
            else:
                self.status.set(tr('Отменено.'))
            self._set_buttons()
        self.top.after(100, self._poll)

    def select_video(self, *, transcribe=False):
        self.pause_playback()
        selected = filedialog.askopenfilename(parent=self.top, filetypes=file_types(VIDEO_TYPES))
        if selected:
            self._load_video(Path(selected), transcribe=transcribe)

    def _load_video(self, source, *, transcribe=False, draft=None):
        tools = resolve_video_tools(self.editor.ffmpeg_path.get())
        if not tools:
            messagebox.showerror(APP_NAME, tr('Пара FFmpeg и FFprobe не найдена.'), parent=self.top)
            return False
        self.preview_ticket += 1
        self.preview_request = None
        self.status.set(tr('Читаю длительность: ') + source.name)

        def load(_cancel, _notify):
            ffmpeg, ffprobe = tools
            identity = file_identity(source)
            return source, ffmpeg, probe_media(ffprobe, str(source)), frame_at(ffmpeg, source, 0), identity, draft

        self._start('open-transcribe' if transcribe else 'open', load)
        return True

    def import_srt(self):
        self.pause_playback()
        name = filedialog.askopenfilename(parent=self.top, filetypes=((tr('Субтитры'), '*.srt'),))
        if name:
            self.status.set(tr('Загрузка субтитров…'))
            self._start('cues', lambda _cancel, _notify: read_srt(Path(name)))

    def auto_captions(self, *, resume_device=None):
        if self.source is None:
            self.select_video(transcribe=True)
            return
        if not self.info.has_audio:
            self.status.set(tr('В видео нет звуковой дорожки.'))
            return
        tools = _whisper_tools()
        if tools is None:
            messagebox.showerror(APP_NAME, tr('Не найдены Whisper и модель для распознавания в tools/whisper.'), parent=self.top)
            return
        whisper, model = tools
        model = model.with_name(self.quality.get())
        if not model.is_file():
            messagebox.showerror(APP_NAME, tr('Не найдена модель {0} в tools/whisper.').format(model.name), parent=self.top)
            return
        vad_model = model.with_name(VAD_MODEL_NAME) if self.speech_only.get() else None
        if vad_model is not None and not vad_model.is_file():
            messagebox.showerror(APP_NAME, tr('Для режима «Только речь» добавь модель {0} в tools/whisper.').format(VAD_MODEL_NAME), parent=self.top)
            return
        spoken_language = LANGUAGES.get(self.language.get(), 'auto')
        device = resume_device or self.editor.whisper_device.get()
        self.pending_recognition = {'language': spoken_language, 'quality': model.name,
                                    'speech_only': vad_model is not None, 'device': device}
        checkpoint = self.recognition_checkpoint if self.save_draft() else None
        if checkpoint is None:
            self.pending_recognition = None
        ffmpeg, source, duration = self.ffmpeg, self.source, self.info.duration

        def recognize(cancel, notify):
            detected, devices = [], []
            cues = transcribe(ffmpeg, source, whisper, model, spoken_language, cancel, notify,
                              duration=duration, vad_model=vad_model, on_language=detected.append,
                              checkpoint=checkpoint, device=device, on_device=devices.append)
            return cues, (detected[0] if detected else None), devices

        self._start('transcribed', recognize)

    def _finish_recognition(self):
        pending = self.pending_recognition
        self.pending_recognition = None
        if self.save_draft():
            try:
                self.recognition_checkpoint.unlink(missing_ok=True)
            except OSError:
                pass
        else:
            self.pending_recognition = pending

    def resume_recognition(self):
        if self.pending_recognition is not None:
            self.quality.set(self.pending_recognition['quality'])
            self._set_language(self.pending_recognition['language'])
            self.speech_only.set(self.pending_recognition['speech_only'])
            self.auto_captions(resume_device=self.pending_recognition.get('device', 'cpu'))

    def _subtitle_language(self):
        return LANGUAGES.get(self.language.get()) or self.detected_language or ('uk' if language() == 'uk' else 'ru')

    def _load_cues(self, cues, *, imported=False):
        self._clear_spelling()
        self.cues = sorted(cues, key=lambda cue: cue.start)
        self.show_example = not self.cues
        self.import_hold_available = imported and bool(self.cues)
        self.result = None
        self.starts = [cue.start for cue in self.cues]
        self._refresh_listing(0)
        self.status.set(tr('Загружено фраз: {0}').format(len(self.cues)))

    def _refresh_listing(self, index):
        self.listing.delete(*self.listing.get_children())
        for row_index, cue in enumerate(self.cues):
            tags = ('spelling',) if row_index in self.spelling_issues else ()
            self.listing.insert('', 'end', iid=str(row_index), tags=tags,
                                values=(_time_label(cue.start), ' '.join(cue.text.split())))
        if self.cues:
            self._select_row(min(index, len(self.cues) - 1))
        else:
            self.select_cue()

    def _select_row(self, index):
        row = str(index)
        self.listing.selection_set(row)
        self.listing.focus(row)
        self.listing.see(row)
        self.select_cue()

    def add_cue(self):
        if self.job_cancel is not None:
            return
        self.pause_playback()
        duration = round(self.info.duration * 1000) if self.info is not None else None
        start = round(self.time.get() * 1000)
        end = start + 2000
        if duration is not None:
            if start >= duration:
                start = max(0, duration - 2000)
            end = min(start + 2000, duration)

        top = tk.Toplevel(self.top, name='new_phrase', bg=BG, padx=14, pady=14)
        top.withdraw()
        top.transient(self.top)
        top.title(tr('Добавить фразу'))
        editor = self.editor
        times = tk.Frame(top, bg=BG)
        times.pack(fill='x')
        inputs = []
        for column, (name, label, value) in enumerate((
            ('start', tr('Начало фразы'), start),
            ('end', tr('Конец фразы'), end),
        )):
            times.columnconfigure(column, weight=1)
            padding = (0, 8) if column == 0 else (8, 0)
            editor._label(times, label, 10, bg=BG).grid(row=0, column=column, sticky='w', padx=padding)
            entry = ttk.Entry(times, name=name, style='Ad.TEntry', width=16)
            entry.grid(row=1, column=column, sticky='ew', padx=padding)
            entry.insert(0, _time_label(value))
            inputs.append(entry)
        editor._label(top, tr('Время в секундах, ММ:СС или ЧЧ:ММ:СС.'), 9, MUTED, bg=BG,
                      wraplength=380, justify='left').pack(anchor='w', pady=(5, 10))
        editor._label(top, tr('Фраза'), 10, bg=BG).pack(anchor='w')
        phrase = tk.Text(top, name='phrase', height=3, width=36, bg=PANEL2, fg=FG, insertbackground=FG,
                         wrap='word', font=(FONT, 10), bd=0, padx=6, pady=5)
        phrase.pack(fill='both', expand=True)
        feedback = tk.StringVar(top)
        editor._label(top, '', 9, FG, bg=BG, textvariable=feedback, wraplength=380, justify='left').pack(
            anchor='w', pady=(5, 3))
        actions = tk.Frame(top, bg=BG)
        actions.pack(fill='x')

        def close():
            top.destroy()
            self.top.grab_set()
            self.listing.focus_set()

        def save():
            text = phrase.get('1.0', 'end-1c').strip()
            if not text:
                feedback.set(tr('Введи текст фразы.'))
                phrase.focus_set()
                return
            try:
                start_ms, end_ms = (round(parse_time(entry.get()) * 1000) for entry in inputs)
            except (ValueError, OverflowError):
                feedback.set(tr('Неверный формат времени. Используй секунды, ММ:СС или ЧЧ:ММ:СС.'))
                return
            if end_ms <= start_ms:
                feedback.set(tr('Конец фразы должен быть позже начала.'))
                return
            if duration is not None and end_ms > duration:
                feedback.set(tr('Время фразы выходит за длительность видео.'))
                return
            close()
            self._insert_cue(Cue(start_ms, end_ms, text))

        editor._btn(actions, tr('Сохранить'), save, 'primary', compact=True).pack(side='left')
        editor._btn(actions, tr('Отмена'), close, compact=True).pack(side='left', padx=(6, 0))
        top.protocol('WM_DELETE_WINDOW', close)
        top.bind('<Escape>', lambda _event: close())
        top.update_idletasks()
        width = max(410, top.winfo_reqwidth())
        height = top.winfo_reqheight() + 20
        x = self.top.winfo_rootx() + (self.top.winfo_width() - width) // 2
        y = self.top.winfo_rooty() + (self.top.winfo_height() - height) // 2
        top.minsize(width, height)
        top.geometry(f'{width}x{height}+{x}+{y}')
        top.deiconify()
        top.grab_set()
        phrase.focus_set()

    def _insert_cue(self, cue):
        index = bisect_right(self.starts, cue.start)
        self.cues.insert(index, cue)
        self.starts.insert(index, cue.start)
        self.show_example = False
        self.result = None
        self.spelling_issues = {
            i if i < index else i + 1: issues for i, issues in self.spelling_issues.items()
        }
        self._refresh_listing(index)
        self.status.set(tr('Фраза добавлена.'))
        self._schedule_draft()

    def move_cue(self, offset):
        index = self._selected()
        if index is None or self.job_cancel is not None:
            return
        target = index + offset
        if not 0 <= target < len(self.cues):
            return
        self.pause_playback()
        selected, neighbor = self.cues[index], self.cues[target]
        selected_issues = self.spelling_issues.get(index, ())
        neighbor_issues = self.spelling_issues.get(target, ())
        for row, phrase, slot, issues in ((index, neighbor, selected, neighbor_issues),
                                          (target, selected, neighbor, selected_issues)):
            duration = slot.end - slot.start
            word_times = tuple(
                slot.start + min(duration - 1, max(0, (time - phrase.start) * duration // (phrase.end - phrase.start)))
                for time in phrase.word_starts
            )
            self.cues[row] = replace(phrase, start=slot.start, end=slot.end, word_starts=word_times)
            self.listing.set(str(row), 'text', ' '.join(phrase.text.split()))
            self._set_spelling(row, issues)
        self.result = None
        self._select_row(target)
        self.listing.focus_set()
        self.status.set(tr('Фраза перемещена.'))
        self._schedule_draft()

    def delete_cue(self, _event=None):
        index = self._selected()
        if index is None or self.job_cancel is not None:
            return 'break'
        self.pause_playback()
        del self.cues[index]
        del self.starts[index]
        self.spelling_issues = {
            i if i < index else i - 1: issues for i, issues in self.spelling_issues.items() if i != index
        }
        self.result = None
        self.import_hold_available = self.import_hold_available and bool(self.cues)
        self._refresh_listing(index)
        self.listing.focus_set()
        self.status.set(tr('Фраза удалена.'))
        self._schedule_draft()
        return 'break'

    def _hold_imported_cues(self):
        if not self.import_hold_available or self.job_cancel is not None:
            return
        duration = round(self.info.duration * 1000) if self.info is not None else None
        self.cues = hold_captions(self.cues, duration)
        self.import_hold_available = False
        self.result = None
        self.status.set(tr('Задержка добавлена к импортированным субтитрам.'))
        self._schedule_draft()
        self.redraw()
        self._set_buttons()

    def _selected(self):
        selection = self.listing.selection()
        return int(selection[0]) if selection else None

    def _replace_text(self, phrase):
        self.text.delete('1.0', 'end')
        self.text.insert('1.0', phrase)
        self.text.edit_modified(False)

    def select_cue(self, _event=None):
        index = self._selected()
        self._set_buttons()
        if _event is not None and index == self._text_row:
            return
        self._text_row = index
        self._replace_text(self.cues[index].text if index is not None else '')
        self._schedule_draft()
        if index is None:
            self.redraw()
            return
        self.pause_playback()
        cue = self.cues[index]
        self._mark_spelling(index)
        self.time.set(cue.start / 1000)
        if not self._loading_draft:
            self.request_frame()

    def apply_edit(self):
        index = self._selected()
        if index is None:
            return
        text = self.text.get('1.0', 'end-1c').strip()
        if not text:
            self.status.set(tr('Введи текст фразы.'))
            return
        cue = self.cues[index]
        starts = cue.word_starts if len(cue.text.split()) == len(text.split()) else ()
        self.cues[index] = replace(cue, text=text, word_starts=starts)
        self.listing.set(str(index), 'text', ' '.join(text.split()))
        self._set_spelling(index, ())
        self._mark_spelling(index)
        self._schedule_draft()
        self.redraw()

    def _clear_spelling(self, *_args):
        for index in self.spelling_issues:
            self.listing.item(str(index), tags=())
        self.spelling_issues.clear()
        self.text.tag_remove('spelling', '1.0', 'end')

    def _set_spelling(self, index, issues):
        if issues:
            self.spelling_issues[index] = issues
        else:
            self.spelling_issues.pop(index, None)
        self.listing.item(str(index), tags=('spelling',) if issues else ())

    def _mark_spelling(self, index):
        self.text.tag_remove('spelling', '1.0', 'end')
        text = self.text.get('1.0', 'end-1c')
        if index is None or text != self.cues[index].text:
            return
        for issue in self.spelling_issues.get(index, ()):
            locations = []
            for offset in (issue.start, issue.end):
                before = text[:offset]
                line = before.count('\n') + 1
                column = self.text.tk.call('string', 'length', before.rsplit('\n', 1)[-1])
                locations.append(f'{line}.{column}')
            self.text.tag_add('spelling', *locations)

    def ask_qwen(self):
        selection = self.text.tag_ranges('sel')
        text = self.text.get(*(selection or ('1.0', 'end-1c'))).strip()
        if not text:
            self.status.set(tr('Введи текст фразы.'))
            return
        HelpAssistant(self.top).open_for_subtitles(text)

    def check_spelling(self):
        if not self.cues:
            return
        language = self._subtitle_language()
        texts = tuple(cue.text for cue in self.cues)

        def check(cancel, notify):
            notify(tr('Проверка орфографии…'))
            report = {}
            for index, text in enumerate(texts):
                if cancel.is_set():
                    break
                issues = find_issues(text, language)
                if issues:
                    report[index] = issues
            return language, texts, report

        self._start('spelling', check)

    def _show_spelling_results(self, language, texts, report):
        if language != self._subtitle_language():
            return
        self._clear_spelling()
        for index, issues in report.items():
            if index < len(self.cues) and self.cues[index].text == texts[index]:
                self._set_spelling(index, issues)
        count = sum(map(len, self.spelling_issues.values()))
        if count:
            index = self._selected()
            if index not in self.spelling_issues:
                index = next(iter(self.spelling_issues))
                self.listing.selection_set(str(index))
                self.listing.see(str(index))
                self.select_cue()
            self._mark_spelling(index)
        self.status.set(tr('Подсвечено слов: {0}. Варианты — правой кнопкой.').format(count)
                        if count else tr('Словарь не нашёл ошибок.'))

    def spelling_menu(self, event):
        index = self._selected()
        if index is None or index not in self.spelling_issues or self.job_cancel is not None:
            return
        text = self.text.get('1.0', 'end-1c')
        if text != self.cues[index].text:
            return
        offset = len(self.text.get('1.0', f'@{event.x},{event.y}'))
        issue = next((item for item in self.spelling_issues[index] if item.start <= offset < item.end), None)
        if issue is None:
            return
        language = self._subtitle_language()
        point = (event.x_root, event.y_root)
        self._start('spelling-menu', lambda _cancel, _notify: (
            index, text, issue, language, point, suggestions(issue, language),
        ))
        return 'break'

    def _show_spelling_menu(self, index, text, issue, language, point, options):
        if (self._selected() != index or text != self.text.get('1.0', 'end-1c')
                or language != self._subtitle_language()):
            return
        menu = self.spelling_popup
        menu.delete(0, 'end')
        for option in options:
            menu.add_command(label=option, command=lambda value=option: self._replace_word(index, text, issue, value))
        if not options:
            menu.add_command(label=tr('Нет вариантов'), state='disabled')
        try:
            menu.tk_popup(*point)
        finally:
            menu.grab_release()

    def _replace_word(self, index, original, issue, word):
        if self._selected() != index or self.cues[index].text != original:
            return
        updated = original[:issue.start] + word + original[issue.end:]
        self.text.delete('1.0', 'end')
        self.text.insert('1.0', updated)
        self.apply_edit()
        self._set_spelling(index, find_issues(updated, self._subtitle_language()))
        self._mark_spelling(index)

    def save_srt(self):
        self.pause_playback()
        if not self.cues:
            self.status.set(tr('Сначала добавь субтитры.'))
            return
        path = filedialog.asksaveasfilename(parent=self.top, defaultextension='.srt',
                                            filetypes=((tr('Субтитры'), '*.srt'),))
        if path:
            try:
                document = '\n\n'.join(f'{index}\n{_time_label(cue.start)} --> {_time_label(cue.end)}\n{caption_lines(cue.text)}'
                                        for index, cue in enumerate(self.cues, start=1))
                Path(path).write_text(document + '\n', encoding='utf-8-sig')
                self.status.set(tr('Готово: ') + Path(path).name)
            except OSError as exc:
                messagebox.showerror(APP_NAME, str(exc), parent=self.top)

    def request_frame(self, _value=None):
        self.redraw()
        if not self.source:
            return
        seconds = min(self.time.get(), max(0, self.info.duration - .07))
        self.preview_ticket += 1
        self.preview_request = (self.preview_ticket, self.ffmpeg, self.source, seconds)
        if not self.preview_running:
            self._read_preview()

    def _slider_changed(self, _value):
        if self.playback is None:
            self._schedule_draft()
            self.request_frame()

    def toggle_playback(self):
        if self.playback is not None:
            self.pause_playback()
            return
        if self.source is None or self.job_cancel is not None:
            return
        start = self.time.get()
        if start >= self.info.duration - .04:
            start = 0
            self.time.set(0)
        self.preview_ticket += 1
        self.preview_request = None
        self.playback = VideoPreview(self.ffmpeg, self.source, start, self.info.duration, self.frame_size,
                                     float(Fraction(self.info.fps)), self.info.has_audio)
        self._set_buttons()
        self._playback_tick(self.playback)

    def pause_playback(self):
        if self.playback is not None:
            self.playback.close()
            self.playback = None
            self._schedule_draft()
            self._set_buttons()

    def _playback_tick(self, playback):
        if self.playback is not playback:
            return
        if playback.error:
            self.pause_playback()
            self.status.set(playback.error)
            return
        position, frame = playback.poll()
        self.time.set(position)
        if frame is not None:
            self.image = frame
        self.redraw()
        if position >= playback.duration:
            self.pause_playback()
        else:
            self.top.after(20, self._playback_tick, playback)

    def _read_preview(self):
        ticket, ffmpeg, source, seconds = self.preview_request
        self.preview_request = None
        self.preview_running = True

        def read():
            try:
                image = frame_at(ffmpeg, source, seconds)
            except Exception:
                image = None
            self.jobs.put(('frame', (ticket, image)))

        threading.Thread(target=read, daemon=True, name='jetvideo-caption-preview').start()

    def _style(self):
        values = [float(variable.get().replace(',', '.')) for variable in (self.size, self.width, self.x, self.y)]
        size, width, x, y = values
        outline = int(self.outline.get())
        if not (1 <= size <= 12 and 25 <= width <= 100 and 0 <= x <= 100 and 0 <= y <= 100 and 0 <= outline <= 10):
            raise ValueError(tr('Проверь размер, ширину, координаты и обводку субтитров.'))
        return SubtitleStyle(self.font.get(), size, width, x, y, self.selected_color, self.selected_accent,
                             self.highlight.get(), self.background.get(), outline)

    def choose_color(self, accent):
        hex_color = colorchooser.askcolor(self.selected_accent if accent else self.selected_color, parent=self.top)[1]
        if hex_color:
            if accent:
                self.selected_accent = hex_color
            else:
                self.selected_color = hex_color
            self._schedule_draft()
            self.redraw()

    def redraw(self):
        if self.image is None or self.canvas.winfo_width() < 2 or self.canvas.winfo_height() < 2:
            return
        width, height = self.image.size
        scale = min(self.canvas.winfo_width() / width, self.canvas.winfo_height() / height)
        w, h = max(1, round(width * scale)), max(1, round(height * scale))
        x, y = (self.canvas.winfo_width() - w) // 2, (self.canvas.winfo_height() - h) // 2
        self.video_box = x, y, w, h
        frame_key = self.image, w, h
        if self.frame_cache is None or self.frame_cache[0] is not self.image or self.frame_cache[1:] != (w, h):
            frame = self.image.resize((w, h), Image.Resampling.BILINEAR)
            self.preview_photo = ImageTk.PhotoImage(frame, master=self.top)
            self.canvas.itemconfigure(self.frame_item, image=self.preview_photo)
            self.frame_cache = frame_key
        self.canvas.coords(self.frame_item, x, y)
        time_ms = round(self.time.get() * 1000)
        index = cue_at(self.cues, self.starts, time_ms)
        if index is None and not self.show_example:
            self.timing.configure(text='')
            self.canvas.itemconfigure(self.caption_item, state='hidden')
            return
        example = 'Її ґаджет знімає відео.' if self.language.get() == 'Українська' else 'Ёлку уже нарядили.'
        cue = self.cues[index] if index is not None else Cue(0, 4000, example)
        try:
            style = self._style()
        except ValueError:
            self.canvas.itemconfigure(self.caption_item, state='hidden')
            return
        active = bisect_right(word_starts(cue), time_ms) - 1 if style.highlight else None
        painter_key = style, self.frame_size
        if self.painter_settings != painter_key:
            self.painter = CaptionPainter(style, self.frame_size)
            self.painter_settings = painter_key
        caption_key = painter_key, cue, active, w, h
        if self.caption_cache != caption_key:
            layout = self.painter.layout(cue)
            picture = self.painter.paint(layout, active)
            sx, sy = w / self.frame_size[0], h / self.frame_size[1]
            picture = picture.resize((max(1, round(picture.width * sx)), max(1, round(picture.height * sy))),
                                     Image.Resampling.LANCZOS)
            self.caption_photo = ImageTk.PhotoImage(picture, master=self.top)
            self.caption_offset = round(layout[0][0] * sx), round(layout[0][1] * sy)
            self.canvas.itemconfigure(self.caption_item, image=self.caption_photo)
            self.caption_cache = caption_key
        self.canvas.coords(self.caption_item, x + self.caption_offset[0], y + self.caption_offset[1])
        self.canvas.itemconfigure(self.caption_item, state='normal')
        self.timing.configure(text=(tr('Подсветка слов приблизительная.') if style.highlight and not cue.word_starts else ''))

    def move_caption(self, event):
        if not self.video_box:
            return
        x, y, w, h = self.video_box
        position = (round(100 * max(0, min(w, event.x - x)) / w, 1),
                    round(100 * max(0, min(h, event.y - y)) / h, 1))
        if self.local_position.get():
            index = cue_at(self.cues, self.starts, round(self.time.get() * 1000))
            if index is not None:
                self.cues[index] = replace(self.cues[index], position=position)
                self._schedule_draft()
                self.redraw()
        else:
            self.x.set(f'{position[0]:g}')
            self.y.set(f'{position[1]:g}')

    def export(self, *, use_nvenc=False, resume=None):
        self.pause_playback()
        if not self.source or not self.cues:
            self.status.set(tr('Выбери видео и добавь субтитры.'))
            return
        try:
            style = self._style()
            step = resume['step'] if resume is not None else (
                parse_time(self.keyframes.get()) if self.keyframes.get().strip() else 0)
        except ValueError as exc:
            self.status.set(str(exc))
            return
        if resume is not None:
            path = resume['path']
            use_nvenc = resume['use_nvenc']
        else:
            path = filedialog.asksaveasfilename(parent=self.top, initialdir=str(self.source.parent),
                                                initialfile=self.source.stem + '_subtitles.mp4',
                                                defaultextension='.mp4', filetypes=(('MP4', '*.mp4'),))
        if path:
            destination = Path(path).resolve()
            if destination.exists():
                if resume is not None:
                    self.pending_export = None
                    self.save_draft()
                    self._set_buttons()
                self.status.set(tr('Этот MP4 уже существует. Проверь его в папке или выбери новое имя.'))
                return
            self.pending_export = {'path': str(destination), 'step': step, 'use_nvenc': use_nvenc}
            recover = self.save_draft()
            if not recover:
                self.pending_export = None
            ffmpeg, source, info, frame_size, cues = self.ffmpeg, self.source, self.info, self.frame_size, tuple(self.cues)

            def render(cancel, notify):
                result = export_subtitled(
                    ffmpeg, source, destination, info, frame_size, cues, style, step, cancel, notify,
                    use_nvenc=use_nvenc, recover=recover)
                return (result, step) if result else None

            self._start('export', render)

    def resume_export(self):
        if self.pending_export is not None:
            self.export(resume=self.pending_export)

    def send_to_cut(self):
        if self.result and self.result.is_file() and self.job_cancel is None:
            self.editor.video_files = [str(self.result)]
            self.editor.refresh_video_list()
            self.editor.export_mode.set('cut')
            if self.result_step:
                self.editor.cut_duration.set(f'{self.result_step:g}')
                if self.editor.cut_banners.get() == 'Без баннеров':
                    self.editor.cut_fast.set(True)
            self.editor._on_change()
            self.close()
