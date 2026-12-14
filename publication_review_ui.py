from __future__ import annotations

from datetime import datetime, timezone
from fractions import Fraction
import queue
import re
from subprocess import TimeoutExpired
import threading
import tkinter as tk

from PIL import Image, ImageTk

from app_info import resolve_video_tools
from guide_ui import place_window
from i18n import tr
from publisher_colors import BORDER, FG, FONT, INPUT_BG, MUTED, PANEL, PINE_TEXT, RED
from subtitles import frame_at
from ui_widgets import dark_window_caption, rounded_button
from video_ad_inserter_core import probe_media
from video_preview import VideoPreview


HASHTAGS = re.compile(r'(?:#\w+(?:\s+|$))+')


def split_review_caption(caption):
    lines = caption.rstrip().splitlines()
    tags = []
    while lines and HASHTAGS.fullmatch(lines[-1].strip()):
        tags[0:0] = lines.pop().strip().split()
    return '\n'.join(lines).rstrip(), ' '.join(tags)


def parse_review_time(text, zone):
    try:
        wall = datetime.strptime(text.strip(), '%d.%m.%Y %H:%M')
    except ValueError:
        raise ValueError(tr('Введи дату и время в формате ДД.ММ.ГГГГ ЧЧ:ММ.')) from None
    candidates = set()
    try:
        for fold in (0, 1):
            instant = wall.replace(tzinfo=zone, fold=fold).astimezone(timezone.utc)
            if instant.astimezone(zone).replace(tzinfo=None) == wall:
                candidates.add(instant)
    except OverflowError:
        raise ValueError(tr('Выбери дату и время в будущем.')) from None
    if len(candidates) != 1:
        raise ValueError(tr('Выбери другое время. Этот час попадает на перевод часов.'))
    return candidates.pop()


class PublicationReviewDialog(tk.Toplevel):
    def __init__(self, parent, item, path, profile_name, save, approve, *, zone):
        super().__init__(parent)
        self.withdraw()
        self.title(tr('Одобрение публикации'))
        self.transient(parent.winfo_toplevel())
        self.configure(bg=PANEL, padx=16, pady=14)
        self.minsize(530, 420)
        self.item = item
        self.path = path
        self.save = save
        self.approve = approve
        self.playback = None
        self.photo = None
        self.info = None
        self.position = 0.0
        self.media = None
        self.preview_events = queue.Queue()
        self.zone = zone
        self.wall_time = item.due_at.astimezone(self.zone).strftime('%d.%m.%Y %H:%M')
        self.caption, self.tags = split_review_caption(item.caption)
        self.protocol('WM_DELETE_WINDOW', self.destroy)
        self.bind('<Escape>', lambda _event: self.destroy())

        heading = tk.Label(self, text=item.filename, bg=PANEL, fg=FG, font=(FONT, 13, 'bold'),
                           anchor='w', justify='left')
        heading.pack(fill='x')
        heading.bind('<Configure>', lambda e: heading.configure(wraplength=max(1, e.width)))
        tk.Label(self, text=' · '.join(dict.fromkeys(filter(None, (profile_name, item.channel)))),
                 bg=PANEL, fg=PINE_TEXT, font=(FONT, 10)).pack(anchor='w', pady=(2, 11))
        body = tk.Frame(self, bg=PANEL)
        body.pack(fill='both', expand=True)
        player = tk.Frame(body, bg=PANEL)
        player.pack(side='left', fill='both', expand=True, padx=(0, 13))
        self.canvas = tk.Canvas(player, bg=INPUT_BG, width=200, height=255, bd=0,
                                highlightthickness=1, highlightbackground=BORDER)
        self.canvas.pack(fill='both', expand=True)
        self.canvas.bind('<Configure>', lambda _event: self._paint())
        self.picture = self.canvas.create_image(0, 0, anchor='center')
        self.preview_hint = self.canvas.create_text(0, 0, fill=MUTED, font=(FONT, 10),
                                                    text=tr('Загрузка предпросмотра…'), justify='center')
        self.play_button = rounded_button(player, tr('Воспроизвести'), self._toggle_play,
                                          size=9, compact=True)
        self.play_button.pack(fill='x', pady=(7, 0))
        self.play_button.state(['disabled'])

        form = tk.Frame(body, bg=PANEL)
        form.pack(side='left', fill='both', expand=True)
        self.time_var = tk.StringVar(self, value=self.wall_time)
        self.tags_var = tk.StringVar(self, value=self.tags)
        self._label(form, tr('Дата и время публикации · {0}').format(item.timezone)).pack(anchor='w')
        self._entry(form, self.time_var).pack(fill='x', pady=(4, 10), ipady=5)
        self._label(form, tr('Текст публикации')).pack(anchor='w')
        self.caption_box = tk.Text(form, bg=INPUT_BG, fg=FG, insertbackground=FG,
                                   font=(FONT, 10), height=5, width=27, wrap='word',
                                   borderwidth=0, padx=7, pady=6, highlightthickness=1,
                                   highlightbackground=BORDER)
        self.caption_box.pack(fill='both', expand=True, pady=(4, 10))
        self.caption_box.insert('1.0', self.caption)
        self._label(form, tr('Хештеги публикации')).pack(anchor='w')
        self._entry(form, self.tags_var).pack(fill='x', pady=(4, 0), ipady=5)

        self.note = tk.Label(self, bg=PANEL, fg=MUTED, font=(FONT, 9), anchor='w', justify='left')
        self.note.pack(fill='x', pady=(7, 0))
        self.note.bind('<Configure>', lambda e: self.note.configure(wraplength=max(1, e.width)))
        buttons = tk.Frame(self, bg=PANEL)
        buttons.pack(fill='x', pady=(6, 0))
        self.approve_button = rounded_button(buttons, tr('Одобрить и отправить'),
                                             lambda: self._submit(send=True), 'primary', size=9)
        self.approve_button.pack(side='right')
        self.save_button = rounded_button(buttons, tr('Сохранить черновик'),
                                          lambda: self._submit(send=False), size=9)
        self.save_button.pack(side='right', padx=7)
        rounded_button(buttons, tr('Закрыть'), self.destroy, 'ghost', size=9).pack(side='left')

        place_window(self, parent.winfo_toplevel(), 810, 630, .9)
        self.deiconify()
        dark_window_caption(self)
        self.grab_set()
        self.caption_box.focus_set()
        threading.Thread(target=self._read_media, name='publication-review-preview', daemon=True).start()
        self._preview_tick = self.after(40, self._poll_preview)

    @staticmethod
    def _label(parent, text):
        return tk.Label(parent, text=text, bg=PANEL, fg=MUTED, font=(FONT, 9))

    @staticmethod
    def _entry(parent, variable):
        return tk.Entry(parent, bg=INPUT_BG, fg=FG, insertbackground=FG, font=(FONT, 10),
                        relief='flat', borderwidth=0, highlightthickness=1, highlightbackground=BORDER,
                        textvariable=variable)

    def _read_media(self):
        try:
            tools = resolve_video_tools()
            if not tools:
                raise RuntimeError(tr('Не найдены FFmpeg и FFprobe.'))
            ffmpeg, ffprobe = tools
            info = probe_media(ffprobe, str(self.path))
            self.preview_events.put((ffmpeg, info, frame_at(ffmpeg, self.path, 0)))
        except (OSError, RuntimeError, ValueError, TimeoutExpired) as error:
            self.preview_events.put(str(error))

    def _poll_preview(self):
        try:
            data = self.preview_events.get_nowait()
        except queue.Empty:
            data = None
        if isinstance(data, str):
            self.canvas.itemconfigure(self.preview_hint, text=tr('Предпросмотр недоступен'))
        elif data:
            self.ffmpeg, self.info, self.media = data
            self.frame_size = self.media.size
            self.play_button.state(['!disabled'])
            self._paint()
        if self.playback:
            self.position, frame = self.playback.poll()
            if frame is not None:
                self.media = frame
                self._paint()
            if self.playback.error or self.position >= self.info.duration:
                self._pause()
        self._preview_tick = self.after(40, self._poll_preview)

    def _paint(self):
        size = self.canvas.winfo_width(), self.canvas.winfo_height()
        self.canvas.coords(self.picture, size[0] // 2, size[1] // 2)
        self.canvas.coords(self.preview_hint, size[0] // 2, size[1] // 2)
        self.canvas.itemconfigure(self.preview_hint, width=max(1, size[0] - 16))
        if self.media is not None and min(size) > 2:
            frame = self.media.copy()
            frame.thumbnail((size[0] - 2, size[1] - 2), Image.Resampling.BILINEAR)
            self.photo = ImageTk.PhotoImage(frame, master=self)
            self.canvas.itemconfigure(self.picture, image=self.photo)
            self.canvas.itemconfigure(self.preview_hint, state='hidden')

    def _toggle_play(self):
        if self.playback:
            self._pause()
        elif self.info:
            start = self.position if self.position < self.info.duration - .05 else 0
            self.playback = VideoPreview(self.ffmpeg, self.path, start, self.info.duration,
                                         self.frame_size, float(Fraction(self.info.fps)), self.info.has_audio)
            self.play_button.configure(text=tr('Пауза'))

    def _pause(self):
        if self.playback:
            self.playback.close()
            self.playback = None
            self.play_button.configure(text=tr('Воспроизвести'))

    def _submit(self, *, send):
        try:
            time_text = self.time_var.get()
            due = self.item.due_at if time_text == self.wall_time else parse_review_time(time_text, self.zone)
            caption = self.caption_box.get('1.0', 'end-1c')
            tags = self.tags_var.get().strip()
            if tags and not HASHTAGS.fullmatch(tags):
                raise ValueError(tr('Вводи хештеги через пробел, начиная каждый с #.'))
            if caption == self.caption and tags == self.tags:
                text = self.item.caption
            else:
                text = '\n'.join(filter(None, (caption.strip(), ' '.join(tags.split()))))
            if send:
                self._pause()
                self.approve(self, text, due)
                self.approve_button.state(['disabled'])
                self.save_button.state(['disabled'])
                self.note.configure(text=tr('Одобрено. Отправляю в Buffer…'), fg=MUTED)
            else:
                self.save(text, due)
                self.destroy()
        except (OSError, RuntimeError, ValueError) as error:
            self.note.configure(text=str(error), fg=RED)

    def complete(self, error):
        if not error:
            self.destroy()
            return
        self.note.configure(text=error, fg=RED)
        self.approve_button.state(['!disabled'])
        self.save_button.state(['!disabled'])

    def destroy(self):
        if hasattr(self, '_preview_tick'):
            self.after_cancel(self._preview_tick)
        self._pause()
        super().destroy()
