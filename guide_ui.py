from dataclasses import dataclass
from pathlib import Path
import queue
import re
import threading
import tkinter as tk
from tkinter import ttk
from urllib.parse import unquote, urlsplit
import webbrowser

from PIL import Image, ImageTk

from assistant_chat_ui import ChatTranscript
from help_search import HelpTopic, assistant_topics, read_topics, reference_text
from i18n import language, tr
from local_qwen import LocalQwen, MAX_INPUT, QwenCancelled, QwenError, build_messages, format_caption_reply, qwen_files
from publisher_colors import ACCENT, ACCENT_BORDER, BG, BORDER, CYAN, FG, FONT, MUTED, PANEL, SIDEBAR
from ui_widgets import RoundedFrame, brand_logo, dark_window_caption, rounded_button


def headset_icon(master):
    pixels = (
        '..................',
        '......######......',
        '....###....###....',
        '...##........##...',
        '..##..........##..',
        '..#............#..',
        '.##............##.',
        '.####........####.',
        '.####........####.',
        '.####........####.',
        '.####........####.',
        '..###........###..',
        '..............##..',
        '.............##...',
        '.........#####....',
        '.........###......',
        '..................',
        '..................',
    )
    icon = tk.PhotoImage(master=master, width=18, height=18)
    for y, row in enumerate(pixels):
        for x, pixel in enumerate(row):
            if pixel == '#':
                icon.put(MUTED, (x, y))
    return icon


def globe_icon(master):
    icon = tk.PhotoImage(master=master, width=20, height=20)
    for y in range(20):
        for x in range(20):
            dx, dy = x - 9.5, y - 9.5
            distance = dx * dx + dy * dy
            ellipse = (dx / 4) ** 2 + (dy / 8.5) ** 2
            if 59 <= distance <= 82 or (distance < 73 and (abs(dy) < 1 or .72 <= ellipse <= 1.25)):
                icon.put(FG, (x, y))
    return icon


def bind_tooltip(widget, text):
    timer = None
    popup = None

    def hide(_event=None):
        nonlocal timer, popup
        if timer is not None:
            widget.after_cancel(timer)
            timer = None
        if popup is not None:
            if popup.winfo_exists():
                popup.destroy()
            popup = None

    def show():
        nonlocal timer, popup
        timer = None
        popup = tk.Toplevel(widget)
        popup.withdraw()
        popup.overrideredirect(True)
        popup.configure(bg=BG)
        bubble = RoundedFrame(popup, bg=PANEL, border=BORDER, radius=8)
        bubble.pack()
        label = tk.Label(bubble, text=text, bg=PANEL, fg=FG, font=(FONT, 10), padx=10, pady=6,
                         wraplength=330, justify='left')
        label.pack(padx=2, pady=2)
        right = widget.winfo_rootx() + widget.winfo_width()
        x = max(0, right - label.winfo_reqwidth())
        y = widget.winfo_rooty() + widget.winfo_height() + 6
        if y + label.winfo_reqheight() + 4 > widget.winfo_screenheight():
            y = widget.winfo_rooty() - label.winfo_reqheight() - 9
        popup.geometry(f'+{x}+{y}')
        popup.deiconify()

    def schedule(_event):
        nonlocal timer
        hide()
        timer = widget.after(400, show)

    widget.bind('<Enter>', schedule, add='+')
    for event in ('<Leave>', '<ButtonPress>', '<Destroy>'):
        widget.bind(event, hide, add='+')


def place_window(window, parent, max_width, max_height, screen_fraction):
    screen_width = window.winfo_screenwidth()
    screen_height = window.winfo_screenheight()
    width = min(max_width, int(screen_width * screen_fraction))
    height = min(max_height, int(screen_height * screen_fraction))
    x = parent.winfo_rootx() + (parent.winfo_width() - width) // 2
    y = parent.winfo_rooty() + (parent.winfo_height() - height) // 2
    x = max(0, min(x, screen_width - width))
    y = max(0, min(y, screen_height - height))
    window.geometry(f'{width}x{height}+{x}+{y}')


def read_png(path):
    with Image.open(path, formats=('PNG',)) as image:
        return image.convert('RGBA')


def scaled_photo(master, source, size):
    image = source if size == source.size else source.resize(size, Image.Resampling.LANCZOS)
    return ImageTk.PhotoImage(image, master=master)


class ScreenshotWindow(tk.Toplevel):
    def __init__(self, parent, source, title):
        super().__init__(parent)
        self.withdraw()
        self.transient(parent)
        self.title(title)
        self.configure(bg=BG)
        place_window(self, parent, 2400, 1350, .9)
        self.minsize(420, 300)
        self.bind('<Escape>', lambda _event: self.destroy())
        self.source = source
        self.photo = None
        self.requested_scale = None
        self.scale = 1.0

        toolbar = tk.Frame(self, bg=PANEL, padx=12, pady=8)
        toolbar.pack(fill='x')
        ttk.Button(toolbar, text=tr('Закрыть'), command=self.destroy).pack(side='right')
        self.fit_button = ttk.Button(toolbar, text=tr('Вписать'), command=self.fit)
        self.fit_button.pack(side='left', padx=(0, 6))
        self.actual_button = ttk.Button(toolbar, text='100%', width=6, command=lambda: self.zoom(1.0))
        self.actual_button.pack(side='left', padx=(0, 6))
        self.zoom_out_button = ttk.Button(toolbar, text='−', width=3, command=lambda: self.zoom(self.scale / 1.25))
        self.zoom_out_button.pack(side='left')
        bind_tooltip(self.zoom_out_button, tr('Уменьшить'))
        self.zoom_in_button = ttk.Button(toolbar, text='+', width=3, command=lambda: self.zoom(self.scale * 1.25))
        self.zoom_in_button.pack(side='left')
        bind_tooltip(self.zoom_in_button, tr('Увеличить'))
        self.percent = tk.Label(toolbar, width=5, bg=PANEL, fg=FG, font=(FONT, 10))
        self.percent.pack(side='left', padx=6)

        body = tk.Frame(self, bg=BG)
        body.pack(fill='both', expand=True)
        body.columnconfigure(0, weight=1)
        body.rowconfigure(0, weight=1)
        self.canvas = tk.Canvas(body, bg=BG, highlightthickness=0, cursor='fleur')
        self.canvas.grid(row=0, column=0, sticky='nsew')
        vertical = ttk.Scrollbar(body, orient='vertical', command=self.canvas.yview)
        horizontal = ttk.Scrollbar(body, orient='horizontal', command=self.canvas.xview)
        vertical.grid(row=0, column=1, sticky='ns')
        horizontal.grid(row=1, column=0, sticky='ew')
        self.canvas.configure(xscrollcommand=horizontal.set, yscrollcommand=vertical.set)
        self.picture = self.canvas.create_image(0, 0, anchor='nw')
        self.canvas.bind('<Configure>', self.render)
        self.canvas.bind('<MouseWheel>', self.scroll)
        self.canvas.bind('<Shift-MouseWheel>', self.scroll_horizontal)
        self.canvas.bind('<Control-MouseWheel>', self.zoom_wheel)
        self.canvas.bind('<ButtonPress-1>', lambda event: self.canvas.scan_mark(event.x, event.y))
        self.canvas.bind('<B1-Motion>', lambda event: self.canvas.scan_dragto(event.x, event.y, gain=1))
        self.deiconify()
        self.canvas.focus_set()

    def render(self, _event=None):
        width, height = self.canvas.winfo_width(), self.canvas.winfo_height()
        scale = self.requested_scale
        if scale is None:
            scale = min(1.0, width / self.source.width, height / self.source.height)
        size = tuple(max(1, round(length * scale)) for length in self.source.size)
        if self.photo is None or size != (self.photo.width(), self.photo.height()):
            self.photo = scaled_photo(self.canvas, self.source, size)
            self.canvas.itemconfigure(self.picture, image=self.photo)
        image_width, image_height = size
        self.canvas.coords(self.picture, max(0, (width - image_width) // 2), max(0, (height - image_height) // 2))
        self.extent = max(width, image_width), max(height, image_height)
        self.canvas.configure(scrollregion=(0, 0, *self.extent))
        self.scale = scale
        self.percent.configure(text=f'{scale:.0%}')

    def fit(self):
        self.requested_scale = None
        self.render()
        self.canvas.xview_moveto(0)
        self.canvas.yview_moveto(0)

    def zoom(self, scale, x=None, y=None):
        if self.photo is None:
            return
        if x is None:
            x, y = self.canvas.winfo_width() // 2, self.canvas.winfo_height() // 2
        left, top = self.canvas.coords(self.picture)
        image_x = (self.canvas.canvasx(x) - left) / self.scale
        image_y = (self.canvas.canvasy(y) - top) / self.scale
        self.requested_scale = min(2.0, max(.1, scale))
        self.render()
        left, top = self.canvas.coords(self.picture)
        width, height = self.extent
        self.canvas.xview_moveto((left + image_x * self.scale - x) / width)
        self.canvas.yview_moveto((top + image_y * self.scale - y) / height)

    def scroll(self, event):
        self.canvas.yview_scroll(-3 if event.delta > 0 else 3, 'units')

    def scroll_horizontal(self, event):
        self.canvas.xview_scroll(-3 if event.delta > 0 else 3, 'units')

    def zoom_wheel(self, event):
        self.zoom(self.scale * (1.25 if event.delta > 0 else .8), event.x, event.y)


class GuideWindow(tk.Toplevel):
    _inline = re.compile(r'\[([^\]]+)\]\(([^\s)]+)\)|\*\*([^*]+)\*\*|`([^`]+)`')
    _image = re.compile(r'!\[([^\]]+)\]\(([^\s)]+)\)')
    _heading = re.compile(r'^(#{1,6})\s+(.+)')
    _anchor = re.compile(r'<a name="([a-z0-9-]+)"></a>')

    def __init__(self, parent, readme: Path):
        super().__init__(parent)
        self.withdraw()
        self.readme = readme.resolve()
        self.document = self.readme
        self.sections = []
        self.title(tr('Справка · JetVideo'))
        self.transient(parent)
        self.configure(bg=BG)
        place_window(self, parent, 1400, 1040, .82)
        self.minsize(520, 360)
        self.bind('<Escape>', lambda _event: self.destroy())
        self.screenshot = None
        self.preview_resize = None
        self.assistant = None

        toolbar = tk.Frame(self, bg=PANEL, padx=18, pady=12)
        toolbar.pack(fill='x')
        tk.Label(toolbar, text=tr('Справка'), bg=PANEL, fg=FG, font=(FONT, 15, 'bold')).pack(side='left')
        rounded_button(toolbar, tr('Закрыть'), self.destroy, compact=True).pack(side='right')
        self.home = rounded_button(toolbar, tr('К началу'), lambda: self.load(self.readme), compact=True)
        self.home.pack(side='right', padx=8)
        rounded_button(toolbar, tr('Задать вопрос'), self.show_assistant, 'accent_subtle',
                       compact=True).pack(side='right')
        style = ttk.Style(self)
        style.configure('Guide.TCombobox', foreground=FG, arrowcolor=FG, padding=6)
        style.map('Guide.TCombobox', fieldbackground=[('readonly', BG)],
                  background=[('readonly', PANEL)], foreground=[('readonly', FG)],
                  selectbackground=[('readonly', BG)], selectforeground=[('readonly', FG)])
        self.option_add('*TCombobox*Listbox.background', BG)
        self.option_add('*TCombobox*Listbox.foreground', FG)
        self.contents = ttk.Combobox(toolbar, state='readonly', width=34, font=(FONT, 10), style='Guide.TCombobox')
        self.contents.pack(side='left', fill='x', expand=True, padx=(16, 8))
        self.contents.bind('<<ComboboxSelected>>', self._jump)

        body = tk.Frame(self, bg=BG)
        body.pack(fill='both', expand=True)
        self.text = tk.Text(body, wrap='word', bg=BG, fg=FG, font=(FONT, 11),
                            selectbackground=ACCENT, relief='flat', highlightthickness=0,
                            padx=24, pady=16, spacing1=2, spacing3=3, cursor='arrow')
        scroll = ttk.Scrollbar(body, orient='vertical', command=self.text.yview)
        scroll.pack(side='right', fill='y')
        self.text.pack(side='left', fill='both', expand=True)
        self.text.configure(yscrollcommand=scroll.set)
        self.text.bind('<Configure>', self.schedule_preview_resize)
        self.text.tag_configure('title', font=(FONT, 23, 'bold'), spacing3=10)
        self.text.tag_configure('section', font=(FONT, 15, 'bold'), foreground=CYAN, spacing1=10, spacing3=5)
        self.text.tag_configure('subsection', font=(FONT, 12, 'bold'), spacing1=6)
        self.text.tag_configure('bold', font=(FONT, 11, 'bold'))
        self.text.tag_configure('code', font=('Consolas', 10), background=PANEL)
        self.text.tag_configure('link', foreground=CYAN, underline=True)
        self.text.tag_configure('table', lmargin1=14, lmargin2=14)
        self.load(self.readme)
        self.deiconify()
        self.text.focus_set()

    def load(self, document):
        self.document = document
        self.sections = [(tr('Начало документа'), '1.0')]
        self.anchor_sections = {}
        self.contents.set('')
        self.text.configure(state='normal')
        for tag in self.text.tag_names():
            if tag.startswith('url_'):
                self.text.tag_delete(tag)
        self.text.delete('1.0', 'end')
        self.previews = []
        try:
            lines = document.read_text(encoding='utf-8-sig').splitlines()
        except (OSError, UnicodeError):
            lines = [tr('Не удалось открыть справку.'), '',
                     tr('Откройте README.md из исходников или распакуйте архив JetVideo заново.')]
        code_block = False
        for line in lines:
            if line.startswith('```'):
                code_block = not code_block
            elif code_block or document.suffix == '.example':
                self.text.insert('end', line + '\n', 'code')
            elif picture := self._image.fullmatch(line):
                self._insert_image(*picture.groups())
            elif anchor := self._anchor.fullmatch(line):
                self.anchor_sections[anchor[1]] = len(self.sections)
            elif heading := self._heading.match(line):
                level = len(heading[1])
                heading_text = heading[2]
                tag = 'title' if level == 1 else 'section' if level == 2 else 'subsection'
                if level == 2:
                    self.sections.append((heading_text, self.text.index('end-1c')))
                self.text.insert('end', heading_text + '\n', tag)
            elif line.startswith('|') and line.endswith('|'):
                cells = [cell.strip() for cell in line[1:-1].split('|')]
                if not all(re.fullmatch(r':?-+:?', cell) for cell in cells):
                    self._insert_inline('  ·  '.join(cells), ('table',))
            else:
                if line.startswith('- '):
                    line = '• ' + line[2:]
                self._insert_inline(line)
        self.text.configure(state='disabled')
        self.resize_previews()
        self.text.yview_moveto(0)
        self.contents.configure(values=[title for title, _ in self.sections])
        self.contents.current(0)

    def open_section(self, document, anchor):
        if self.screenshot is not None and self.screenshot.winfo_exists():
            self.screenshot.destroy()
        if document != self.document:
            self.load(document)
        self.contents.current(self.anchor_sections.get(anchor, 0))
        self._jump()

    def show_assistant(self, mode=None, text=None):
        if self.assistant is None or not self.assistant.winfo_exists():
            self.assistant = HelpAssistant(self, guide=self)
        self.assistant.open(mode, text)

    def open_topic(self, topic):
        if topic.key:
            self.open_section(topic.path, topic.key)
        else:
            if topic.path != self.document:
                self.load(topic.path)
            self.contents.current(topic.section)
            self._jump()
        self.lift()

    def _local_path(self, url):
        parsed = urlsplit(url)
        if parsed.scheme or parsed.netloc or not parsed.path:
            return None
        path = (self.document.parent / unquote(parsed.path)).resolve()
        return path if path.is_relative_to(self.readme.parent) else None

    def _insert_image(self, caption, url):
        path = self._local_path(url)
        if not path or path.suffix.lower() != '.png':
            self.text.insert('end', caption + '\n')
            return
        try:
            image = read_png(path)
        except (OSError, Image.DecompressionBombError):
            self.text.insert('end', caption + '\n')
            return
        button = tk.Button(self.text, command=lambda: self.show_screenshot(image, caption), cursor='hand2',
                           bg=BG, activebackground=PANEL, relief='flat', bd=0, padx=0, pady=0,
                           highlightthickness=1, highlightbackground=BG, highlightcolor=CYAN)
        button.bind('<MouseWheel>', self.scroll_preview)
        button.photo = None
        self.previews.append((button, image))
        self.text.window_create('end', window=button, pady=6)
        self.text.insert('end', '\n')
        self._insert_link(caption, url, ())
        self.text.insert('end', '\n')

    def schedule_preview_resize(self, _event):
        if self.preview_resize is not None:
            self.after_cancel(self.preview_resize)
        if self.previews:
            self.preview_resize = self.after(90, self.resize_previews)

    def resize_previews(self):
        if self.preview_resize is not None:
            self.after_cancel(self.preview_resize)
            self.preview_resize = None
        width = self.text.winfo_width()
        if width <= 1:
            width = self.text.winfo_reqwidth()
        width = max(1, width - 2 * int(self.text.cget('padx')) - 4)
        for button, source in self.previews:
            preview_width = min(width, source.width)
            if button.photo is None or button.photo.width() != preview_width:
                size = preview_width, max(1, round(source.height * preview_width / source.width))
                button.photo = scaled_photo(button, source, size)
                button.configure(image=button.photo)

    def scroll_preview(self, event):
        self.text.yview_scroll(-3 if event.delta > 0 else 3, 'units')

    def show_screenshot(self, image, caption):
        if self.screenshot is not None and self.screenshot.winfo_exists():
            self.screenshot.destroy()
        self.screenshot = ScreenshotWindow(self, image, caption)

    def destroy(self):
        if self.preview_resize is not None:
            self.after_cancel(self.preview_resize)
        super().destroy()

    def _insert_link(self, label, url, tags):
        tag = 'url_' + self.text.index('end-1c')
        self.text.insert('end', label, (*tags, 'link', tag))
        self.text.tag_bind(tag, '<Button-1>', lambda _event: self.after_idle(self._open, url, label))
        self.text.tag_bind(tag, '<Enter>', lambda _event: self.text.configure(cursor='hand2'))
        self.text.tag_bind(tag, '<Leave>', lambda _event: self.text.configure(cursor='arrow'))

    def _insert_inline(self, line, tags=()):
        end = 0
        for match in self._inline.finditer(line):
            self.text.insert('end', line[end:match.start()], tags)
            if match[1] is not None:
                self._insert_link(match[1], match[2], tags)
            else:
                self.text.insert('end', match[3] or match[4], (*tags, 'bold' if match[3] else 'code'))
            end = match.end()
        self.text.insert('end', line[end:] + '\n', tags)

    def _jump(self, _event=None):
        index = self.contents.current()
        if index >= 0:
            self.text.yview(self.sections[index][1])
            self.text.focus_set()

    def _open(self, url, label=None):
        parsed = urlsplit(url)
        if parsed.scheme in ('https', 'http') and parsed.netloc:
            webbrowser.open(url)
        elif parsed.fragment and not (parsed.scheme or parsed.netloc or parsed.path):
            self.open_section(self.document, parsed.fragment)
        elif path := self._local_path(url):
            if path.suffix.lower() in ('.md', '.example') or path.name == 'LICENSE':
                self.load(path)
            elif path.suffix.lower() == '.png':
                try:
                    image = read_png(path)
                except (OSError, Image.DecompressionBombError):
                    return
                self.show_screenshot(image, label or path.stem)


@dataclass
class AssistantTurn:
    question: str
    answer: str = ''
    reference: HelpTopic | None = None
    choices: tuple[HelpTopic, ...] = ()
    copyable: bool = False
    remember: bool = True


class HelpAssistant(tk.Toplevel):
    mode_labels = {
        'help': 'По справке', 'subtitles': 'Субтитры', 'caption': 'Описание и хэштеги', 'chat': 'Чат',
    }

    def __init__(self, parent, *, guide=None):
        super().__init__(parent)
        self.guide = guide
        self.modes = tuple(self.mode_labels) if guide else ('subtitles',)
        files = qwen_files()
        self.model = LocalQwen(files) if files else None
        self._previous_grab = None
        self.title(tr('Помощник JetVideo') if self.model else tr('Помощник по справке'))
        self.transient(parent)
        self.configure(bg=BG)
        place_window(self, parent, 820, 690, .86)
        self.minsize(490, 380)
        self.bind('<Map>', lambda event: dark_window_caption(self) if event.widget is self else None, add='+')
        self.bind('<Escape>', lambda _event: self.destroy())
        self._events = queue.SimpleQueue()
        self._cancel = self._timer = None
        self._threads = {mode: [] for mode in self.modes}
        try:
            self.topics = read_topics(guide.readme, language()) if guide else []
        except (OSError, UnicodeError, ValueError):
            self.topics = []

        header = tk.Frame(self, bg=SIDEBAR)
        header.pack(fill='x')
        self._logo = brand_logo(self, 32)
        self.iconphoto(False, self._logo)
        tk.Label(header, image=self._logo, bg=SIDEBAR).pack(side='left', padx=(16, 10), pady=12)
        identity = tk.Frame(header, bg=SIDEBAR)
        identity.pack(side='left', pady=10)
        title = 'Помощник JetVideo' if self.model else 'Помощник по справке'
        tk.Label(identity, text=tr(title), bg=SIDEBAR, fg=FG, font=(FONT, 12, 'bold')).pack(anchor='w')
        if self.model:
            tk.Label(identity, text='Qwen3.5-2B', bg=SIDEBAR, fg=CYAN,
                     font=(FONT, 9)).pack(anchor='w', pady=(1, 0))
        self.mode_box = ttk.Combobox(header, state='readonly', width=21, style='Guide.TCombobox',
                                     font=(FONT, 10),
                                     values=[tr(self.mode_labels[mode]) for mode in self.modes])
        self.mode_box.current(0)
        if guide and self.model:
            self.mode_box.pack(side='right', padx=16)
            self.mode_box.bind('<<ComboboxSelected>>', lambda _event: self._show_mode())
        tk.Frame(self, bg=BORDER, height=1).pack(fill='x')

        self.transcript = ChatTranscript(self)
        self.transcript.pack(side='top', fill='both', expand=True, pady=(6, 2))
        footer = self._build_composer()
        self._show_mode()
        self.update_idletasks()
        self.minsize(max(490, header.winfo_reqwidth(), footer.winfo_reqwidth() + 30), 380)
        self.question.focus_set()

    def _build_composer(self):
        footer = tk.Frame(self, bg=BG)
        footer.pack(side='bottom', fill='x', padx=15, pady=(4, 10))
        composer = RoundedFrame(footer, bg=PANEL, border=BORDER, radius=14)
        composer.pack(fill='x')
        self.question = tk.Text(composer, width=1, height=2, wrap='word', bg=PANEL, fg=FG, insertbackground=FG,
                                font=(FONT, 11), padx=0, pady=2, bd=0, highlightthickness=0,
                                selectbackground=ACCENT, selectforeground=BG)
        self.question.pack(side='left', fill='both', expand=True, padx=(13, 9), pady=9)
        self.question.bind('<Return>', self._enter)
        self.question.bind('<Control-Return>', self.ask)
        self.question.bind('<Shift-Return>', self._new_line)
        self.question.bind('<FocusIn>', lambda _event: composer.set_colors(border=ACCENT_BORDER))
        self.question.bind('<FocusOut>', lambda _event: composer.set_colors(border=BORDER))
        self._composer_buttons = tk.Frame(composer, bg=PANEL)
        self._composer_buttons.pack(side='right', anchor='s', padx=(0, 10), pady=9)
        self.ask_button = rounded_button(self._composer_buttons, tr('Отправить'), self.ask, 'primary',
                                         glyph='publish', compact=True)
        self.ask_button.pack()
        self.cancel_button = rounded_button(self._composer_buttons, tr('Остановить'), self._stop, 'ghost', compact=True)

        details = tk.Frame(footer, bg=BG)
        details.pack(fill='x', pady=(5, 0))
        self.status = tk.StringVar(self)
        tk.Label(details, bg=BG, fg=MUTED, font=(FONT, 9), textvariable=self.status).pack(side='left', fill='x')
        self.clear_button = rounded_button(details, tr('Очистить чат'), self._clear_history, 'ghost',
                                           compact=True, size=9)
        self.clear_button.pack(side='right')
        return footer

    def _enter(self, event):
        if self._mode() in ('chat', 'help'):
            return self.ask(event)
        return None

    def _new_line(self, _event):
        self.question.insert('insert', '\n')
        return 'break'

    def open(self, mode, text):
        if mode in self.modes and self.model and self._cancel is None:
            if mode != self._mode():
                self.mode_box.current(self.modes.index(mode))
                self._show_mode()
            if text is not None:
                self.question.delete('1.0', 'end')
                self.question.insert('1.0', text)
        self.deiconify()
        self.lift()
        self.question.focus_set()

    def open_for_subtitles(self, text):
        self.open('subtitles', text)
        if self.grab_current() is self.master:
            self.grab_set()
            self._previous_grab = self.master

    def _mode(self):
        return self.modes[self.mode_box.current()]

    def _show_mode(self):
        mode = self._mode()
        hints = {
            'help': 'Например: где взять ключ Buffer или как настроить хештеги?',
            'subtitles': 'Вставь реплики. Qwen предложит вариант текста, который можно скопировать.',
            'caption': 'Опиши, о чём ролик. Qwen предложит подпись и хэштеги.',
            'chat': 'Напиши сообщение, чтобы начать разговор с Qwen.',
        }
        self.transcript.clear()
        available = mode != 'subtitles' or self.model is not None
        self.ask_button.configure(state='normal' if available else 'disabled')
        turns = self._threads[mode]
        if turns:
            for turn in turns:
                self._add_bubbles(turn)
            self.transcript.reveal()
        else:
            message = hints[mode] if available else 'Не удалось запустить локальную модель Qwen.'
            self.transcript.add(tr(message))
        self._set_status_hint()
        self.clear_button.configure(state='normal' if turns else 'disabled')

    def _set_status_hint(self):
        text = 'Enter — отправить · Shift+Enter — новая строка' if self._mode() in ('help', 'chat') else (
            'Ctrl+Enter — отправить')
        self.status.set(tr(text))

    def _copy_answer(self, answer):
        self.clipboard_clear()
        self.clipboard_append(answer)
        self.status.set(tr('Ответ скопирован'))

    def _clear_history(self):
        if self._cancel is not None:
            return
        self._threads[self._mode()].clear()
        self._show_mode()

    def _add_bubbles(self, turn):
        self.transcript.add(turn.question, user=True)
        bubble = self.transcript.add(turn.answer)
        self._update_reply(bubble, turn)
        return bubble

    def _add_turn(self, turn):
        turns = self._threads[self._mode()]
        if not turns:
            self.transcript.clear()
        if len(turns) >= 10:
            turns.pop(0)
            self.transcript.remove_first_turn()
        turns.append(turn)
        self.question.delete('1.0', 'end')
        self._set_status_hint()
        self.clear_button.configure(state='normal')
        return self._add_bubbles(turn)

    def _update_reply(self, bubble, turn):
        bubble.set_note(tr('Из встроенной справки') if turn.reference else '')
        bubble.set_text(turn.answer)
        for button in bubble.actions.winfo_children():
            button.destroy()
        bubble.actions.pack_forget()
        if turn.reference:
            linked = [turn.reference]
            related = {'r2-fields': ('buffer-api', 'r2-bucket'), 'watch': ('first-publication',)}
            linked.extend(item for item in self.topics if item.key in related.get(turn.reference.key, ()))
            for topic in linked:
                bubble.add_action(tr('Открыть раздел') + ' · ' + topic.title,
                                  lambda selected=topic: self._open_topic(selected))
        for topic in turn.choices:
            bubble.add_action(topic.title, lambda selected=topic: self._select_topic(turn, bubble, selected))
        if turn.copyable:
            bubble.add_action(tr('Копировать ответ'), lambda: self._copy_answer(turn.answer))

    def ask(self, _event=None):
        question = self.question.get('1.0', 'end-1c').strip()
        if not question or self._cancel is not None:
            return 'break'
        if len(question) > MAX_INPUT:
            self.status.set(tr('Сократи запрос до {0} знаков.').format(MAX_INPUT))
            return 'break'
        mode = self._mode()
        if mode in ('help', 'chat'):
            turns = self._threads[mode]
            previous = turns[-1] if turns else None
            match = assistant_topics(self.topics, question, previous_question=previous.question if previous else '',
                                     previous_key=previous.reference.key if previous and previous.reference else '',
                                     guide_only=mode == 'help')
            if match is not None:
                topics, confident = match
                turn = AssistantTurn(question)
                if confident:
                    self._set_reference(turn, topics[0])
                else:
                    turn.choices = tuple(topics)
                    turn.answer = tr('Уточни вопрос или выбери подходящую тему.') if len(topics) > 1 else tr(
                        'Подходящего раздела не нашлось. Попробуй уточнить вопрос.')
                self.transcript.reveal(self._add_turn(turn))
                return 'break'
        if self.model:
            self._generate(mode, question)
        return 'break'

    @staticmethod
    def _set_reference(turn, topic):
        turn.reference = topic
        turn.choices = ()
        turn.answer = topic.title + '\n\n' + reference_text(topic, turn.question)
        turn.copyable = True

    def _select_topic(self, turn, bubble, topic):
        self._set_reference(turn, topic)
        self._update_reply(bubble, turn)
        self.transcript.reveal(bubble)

    def _generate(self, mode, question):
        cancel = self._cancel = threading.Event()
        history = tuple((turn.question, turn.answer) for turn in self._threads.get('chat', ()) if turn.remember)
        messages = build_messages(mode, question, language(), history=history)
        turn = AssistantTurn(question, remember=False)
        bubble = self._add_turn(turn)
        bubble.set_text(tr('Qwen готовит ответ…'))
        self.transcript.reveal()
        self.mode_box.configure(state='disabled')
        self.clear_button.configure(state='disabled')
        self.ask_button.pack_forget()
        self.cancel_button.configure(state='normal')
        self.cancel_button.pack()

        def run():
            try:
                result = self.model.answer(messages, cancel, lambda text: self._events.put(('delta', text)))
                self._events.put(('done', result))
            except QwenCancelled:
                self._events.put(('cancelled', ''))
            except QwenError as exc:
                self._events.put(('error', str(exc)))

        threading.Thread(target=run, name='jetvideo-qwen', daemon=True).start()
        self._timer = self.after(45, self._poll, mode, turn, bubble)

    def _poll(self, mode, turn, bubble):
        self._timer = None
        parts = []
        while True:
            try:
                kind, value = self._events.get_nowait()
            except queue.Empty:
                if parts and not self._cancel.is_set():
                    follow = self.transcript.at_end()
                    delta = ''.join(parts)
                    if turn.answer:
                        bubble.append(delta)
                    else:
                        bubble.set_text(delta)
                    turn.answer += delta
                    if follow:
                        self.transcript.reveal()
                self._timer = self.after(45, self._poll, mode, turn, bubble)
                return
            if kind == 'delta':
                parts.append(value)
                continue
            cancelled = self._cancel.is_set() or kind == 'cancelled'
            self._cancel = None
            self.mode_box.configure(state='readonly')
            self.ask_button.configure(state='normal')
            self.cancel_button.pack_forget()
            self.ask_button.pack()
            self.clear_button.configure(state='normal')
            follow = self.transcript.at_end()
            self._set_status_hint()
            if kind == 'done' and not cancelled:
                turn.answer = format_caption_reply(value) if mode == 'caption' else value
                turn.copyable = turn.remember = True
                if mode == 'subtitles':
                    self.status.set(tr('Проверь имена и смысл реплик.'))
            else:
                turn.answer = tr('Ответ остановлен') if cancelled else value
            self._update_reply(bubble, turn)
            if follow:
                self.transcript.reveal()
            return

    def _stop(self):
        if self._cancel is not None:
            self._cancel.set()
            self.cancel_button.configure(state='disabled')
            self.model.close()

    def destroy(self):
        if self._timer is not None:
            self.after_cancel(self._timer)
        if self._cancel is not None:
            self._cancel.set()
        if self.model:
            self.model.close()
        previous_grab = self._previous_grab if self.grab_current() is self else None
        super().destroy()
        if previous_grab is not None and previous_grab.winfo_viewable():
            previous_grab.grab_set()

    def _open_topic(self, topic):
        self.withdraw()
        self.guide.deiconify()
        self.guide.open_topic(topic)
