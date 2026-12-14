from __future__ import annotations

from pathlib import Path
import queue
from subprocess import TimeoutExpired
import threading
import tkinter as tk
from tkinter import ttk

from PIL import Image, ImageTk

from episode_trim import INTERVAL_LABELS, Interval, validate_removals
from guide_ui import place_window
from i18n import tr
from publisher_colors import BORDER, FG, FONT, INPUT_BG, MUTED, PANEL, PINE_TEXT, RED
from subtitles import frame_at
from ui_widgets import dark_window_caption, rounded_button, switch_button
from video_ad_inserter_core import parse_time
from video_preview import VideoPreview


def time_text(seconds):
    minutes, remainder = divmod(round(seconds * 1000), 60000)
    whole, milliseconds = divmod(remainder, 1000)
    return f'{minutes:02d}:{whole:02d}.{milliseconds:03d}'


class EpisodeReviewDialog(tk.Toplevel):
    def __init__(self, parent, episodes, ffmpeg, complete):
        super().__init__(parent)
        self.withdraw()
        self.title(tr('Проверить отрезки серии'))
        self.transient(parent.winfo_toplevel())
        self.configure(bg=PANEL, padx=15, pady=12)
        self.minsize(560, 460)
        self.episodes = episodes
        self.current_episode = None
        self.drafts = []
        for _, analysis in episodes:
            cuts = {**analysis.suggested, **analysis.confirmed}
            self.drafts.append({kind: (kind in analysis.confirmed,
                                       time_text(cuts[kind].start) if kind in cuts else '',
                                       time_text(cuts[kind].end) if kind in cuts else '') for kind in INTERVAL_LABELS})
        self.ffmpeg = ffmpeg
        self.complete = complete
        self.current = None
        self.player = None
        self.position = 0.0
        self.frame = None
        self.photo = None
        self.frame_size = (640, 360)
        self.thumbnails = queue.Queue()
        self.sequence = 0
        self.timer = None
        self.thumbnail_job = None
        self.rows = {}

        if len(episodes) > 1:
            navigation = tk.Frame(self, bg=PANEL)
            navigation.pack(fill='x', pady=(0, 5))
            self._label(navigation, tr('Серии на проверке · {0}').format(len(episodes))).pack(side='left', padx=(0, 9))
            self.episode_picker = ttk.Combobox(navigation, state='readonly', values=[
                f'{i}. {Path(source).name}' for i, (source, _) in enumerate(episodes, start=1)
            ])
            self.episode_picker.pack(side='left', fill='x', expand=True)
            self.episode_picker.bind('<<ComboboxSelected>>', lambda _event: self.show_episode(self.episode_picker.current()))
            rounded_button(navigation, '‹', lambda: self.show_episode(self.current_episode - 1),
                           size=9, compact=True).pack(side='left', padx=(6, 3))
            rounded_button(navigation, '›', lambda: self.show_episode(self.current_episode + 1),
                           size=9, compact=True).pack(side='left')
        else:
            self._label(self, Path(episodes[0][0]).name, fg=FG, size=11).pack(anchor='w')
        self._label(self, tr('Посмотри, что попадёт в вырезание. Отмеченные отрезки можно изменить.')).pack(
            anchor='w', pady=(3, 8),
        )

        tabs = tk.Frame(self, bg=PANEL)
        tabs.pack(fill='x', pady=(0, 8))
        self.fields = tk.Frame(self, bg=PANEL)
        self.fields.pack(fill='x', pady=(0, 8))
        for kind, label in INTERVAL_LABELS.items():
            toggle = tk.BooleanVar(self)
            start = tk.StringVar(self)
            end = tk.StringVar(self)
            tab = rounded_button(tabs, tr(label), lambda key=kind: self.select(key), size=9, compact=True)
            tab.pack(side='left', padx=(0, 5))
            form = tk.Frame(self.fields, bg=PANEL)
            switch_button(form, tr('Вырезать этот отрезок'), toggle).pack(side='left', padx=(0, 12))
            for title, value in (('Начало', start), ('Конец', end)):
                self._label(form, tr(title)).pack(side='left', padx=(0, 4))
                tk.Entry(form, width=11, bg=INPUT_BG, fg=FG, insertbackground=FG, bd=0,
                         highlightthickness=1, highlightbackground=BORDER, textvariable=value,
                         font=(FONT, 10)).pack(side='left', ipady=3, padx=(0, 4))
                rounded_button(form, tr('С кадра'), lambda var=value: var.set(time_text(self.position)),
                               size=8, compact=True).pack(side='left', padx=(0, 8))
            self.rows[kind] = (toggle, start, end, tab, form)
            toggle.trace_add('write', lambda *_: self._refresh_tabs())

        self.canvas = tk.Canvas(self, bg=INPUT_BG, bd=0, highlightbackground=BORDER, highlightthickness=1,
                                cursor='hand2')
        self.canvas.pack(fill='both', expand=True)
        self.picture = self.canvas.create_image(0, 0, anchor='center')
        self.preview_hint = self.canvas.create_text(0, 0, anchor='center', fill=MUTED)
        self.canvas.bind('<Configure>', lambda _event: self._paint())
        self.canvas.bind('<Button-1>', self._toggle_playback)

        self.slider = tk.Scale(self, from_=0, to=1, resolution=.001, orient='horizontal',
                               showvalue=False, bg=PANEL, highlightthickness=0, troughcolor=INPUT_BG,
                               activebackground=PINE_TEXT, bd=0)
        self.slider.pack(fill='x', pady=(4, 0))
        self.slider.bind('<ButtonPress-1>', lambda _event: self._pause())
        self.slider.bind('<ButtonRelease-1>', lambda _event: self.seek(float(self.slider.get())))
        self.slider.bind('<KeyRelease>', lambda _event: self.seek(float(self.slider.get())))

        controls = tk.Frame(self, bg=PANEL)
        controls.pack(fill='x')
        self.play = rounded_button(controls, tr('Воспроизвести'), self._toggle_playback, 'primary', size=9, compact=True)
        self.play.pack(side='left')
        self.segment_play = rounded_button(controls, tr('Показать отрезок'), self._play_segment, size=9, compact=True)
        self.segment_play.pack(side='left', padx=(6, 0))
        self.clock_value = tk.StringVar(self)
        self.clock = tk.Entry(controls, textvariable=self.clock_value, width=11, justify='center', bg=INPUT_BG,
                              fg=FG, insertbackground=FG, readonlybackground=INPUT_BG, bd=0,
                              highlightthickness=1, highlightbackground=BORDER, font=(FONT, 9))
        self.clock.pack(side='left', padx=8)
        self.clock.bind('<Return>', self._seek_from_clock)
        self.note = self._label(self, '')
        self.note.configure(justify='left', anchor='w')
        self.note.pack(fill='x', pady=(6, 5))
        self.note.bind('<Configure>', lambda e: self.note.configure(wraplength=max(1, e.width)))

        buttons = tk.Frame(self, bg=PANEL)
        buttons.pack(fill='x')
        rounded_button(buttons, tr('Пропустить серию'), self._skip_episode, 'ghost', size=9).pack(side='left')
        action = tr('Вырезать выбранное во всех сериях') if len(episodes) > 1 else tr('Вырезать выбранное')
        self.apply_button = rounded_button(buttons, action, self._submit, 'primary', size=9)
        self.apply_button.pack(side='right')

        self.protocol('WM_DELETE_WINDOW', lambda: self._finish(None))
        self.bind('<Escape>', lambda _event: self._finish(None))
        place_window(self, parent.winfo_toplevel(), 880, 680, .92)
        self.deiconify()
        dark_window_caption(self)
        self.grab_set()
        self.show_episode(0)
        self.timer = self.after(38, self._tick)

    def _save_current(self):
        if self.current_episode is not None:
            self.drafts[self.current_episode] = {kind: (toggle.get(), start.get(), end.get())
                                                 for kind, (toggle, start, end, _, _) in self.rows.items()}

    def show_episode(self, index):
        if not 0 <= index < len(self.episodes) or index == self.current_episode:
            return
        self._save_current()
        self.current_episode = index
        source, self.analysis = self.episodes[index]
        self.source = Path(source)
        if len(self.episodes) > 1:
            self.episode_picker.current(index)
        for kind, (toggle, start, end, _, _) in self.rows.items():
            checked, a, b = self.drafts[index][kind]
            start.set(a)
            end.set(b)
            toggle.set(checked)
        self.position = 0
        self.slider.configure(to=self.analysis.duration)
        initial = next(iter(self.analysis.suggested), None) or next(
            (kind for kind in ('op', 'ed') if kind not in self.analysis.confirmed), 'op',
        )
        self.select(initial)

    def _skip_episode(self):
        for toggle, *_ in self.rows.values():
            toggle.set(False)
        if len(self.episodes) == 1:
            self._finish({self.episodes[0][0]: {}})
        elif self.current_episode < len(self.episodes) - 1:
            self.show_episode(self.current_episode + 1)
        else:
            self.note.configure(text=tr('Серия будет пропущена при экспорте.'), fg=MUTED)

    @staticmethod
    def _label(parent, text, *, fg=MUTED, size=9):
        return tk.Label(parent, text=text, bg=PANEL, fg=fg, font=(FONT, size))

    def _refresh_tabs(self):
        for kind, (toggle, _, _, tab, _) in self.rows.items():
            label = tr(INTERVAL_LABELS[kind])
            tab.configure(text=('▸ ' if kind == self.current else '') + ('✓ ' if toggle.get() else '') + label)

    def select(self, kind):
        if self.current:
            self.rows[self.current][-1].pack_forget()
        self.current = kind
        _, start, _, _, form = self.rows[kind]
        form.pack(fill='x')
        self._refresh_tabs()
        if kind in self.analysis.confirmed:
            hint = tr('Границы найдены автоматически. Можно проверить их перед экспортом.')
        elif kind in self.analysis.suggested:
            hint = tr('Проверь предложенные границы и отметь отрезок, если его нужно удалить.')
        else:
            hint = tr('Границы не найдены. Перейди к нужному кадру и укажи начало и конец.')
        if self.analysis.notice and kind not in self.analysis.confirmed:
            hint += f' {self.analysis.notice}'
        self.note.configure(text=hint, fg=MUTED)
        try:
            position = parse_time(start.get())
        except ValueError:
            position = self.position if kind != 'ed' else max(0, self.analysis.duration - 110)
        self.seek(position)

    def seek(self, position):
        self._pause()
        self.position = max(0, min(position, self.analysis.duration - .001))
        self.slider.set(self.position)
        self.clock_value.set(time_text(self.position))
        self.sequence += 1
        sequence, seconds, source = self.sequence, self.position, self.source
        self.frame = None
        self.canvas.itemconfigure(self.picture, image='')
        self.canvas.itemconfigure(self.preview_hint, text=tr('Загрузка предпросмотра…'), state='normal')

        def read_frame():
            try:
                self.thumbnails.put((sequence, frame_at(self.ffmpeg, source, seconds)))
            except (OSError, ValueError, RuntimeError, TimeoutExpired):
                self.thumbnails.put((sequence, None))

        if self.thumbnail_job is not None:
            self.after_cancel(self.thumbnail_job)

        def start_reading():
            self.thumbnail_job = None
            threading.Thread(target=read_frame, daemon=True, name='episode-review-frame').start()

        self.thumbnail_job = self.after(90, start_reading)

    def _read_span(self, kind):
        _, start, end, _, _ = self.rows[kind]
        return self._parse_span(start.get(), end.get(), self.analysis.duration)

    @staticmethod
    def _parse_span(start, end, duration):
        interval = Interval(parse_time(start), parse_time(end))
        if not 0 <= interval.start < interval.end <= duration + .001:
            raise ValueError(tr('Проверь границы. Отрезки должны быть внутри видео и не перекрываться.'))
        return Interval(interval.start, min(interval.end, duration))

    def _play_segment(self):
        if self.player:
            self._pause()
            return
        try:
            span = self._read_span(self.current)
        except ValueError as error:
            self.note.configure(text=str(error), fg=RED)
            return
        self._start_playback(span.start, span.end, self.segment_play)

    def _clock_position(self):
        try:
            return parse_time(self.clock_value.get())
        except ValueError as error:
            self.note.configure(text=str(error), fg=RED)
            return None

    def _seek_from_clock(self, _event):
        position = self._clock_position()
        if position is not None:
            self.seek(position)
        return 'break'

    def _toggle_playback(self, _event=None):
        if self.player:
            self._pause()
        else:
            position = self._clock_position()
            if position is not None:
                if position >= self.analysis.duration:
                    position = 0 if self.position >= self.analysis.duration else self.analysis.duration - .04
                self._start_playback(max(0, position), self.analysis.duration, self.play)
        return 'break'

    def _start_playback(self, start, end, button):
        self.sequence += 1
        if self.thumbnail_job is not None:
            self.after_cancel(self.thumbnail_job)
            self.thumbnail_job = None
        self.position = start
        self.slider.set(start)
        self.clock_value.set(time_text(start))
        self.clock.configure(state='readonly')
        self.end_playback = end
        self.player = VideoPreview(self.ffmpeg, self.source, start, end, self.frame_size,
                                   25, bool(self.analysis.audio))
        button.configure(text=tr('Пауза'))

    def _pause(self):
        if self.player:
            self.player.close()
            self.player = None
            self.clock.configure(state='normal')
            self.play.configure(text=tr('Воспроизвести'))
            self.segment_play.configure(text=tr('Показать отрезок'))

    def _tick(self):
        while not self.thumbnails.empty():
            sequence, frame = self.thumbnails.get_nowait()
            if sequence == self.sequence:
                if frame is not None:
                    self.frame = frame
                    self.frame_size = frame.size
                    self._paint()
                else:
                    self.canvas.itemconfigure(self.preview_hint, text=tr('Предпросмотр недоступен'))
        if self.player:
            self.position, frame = self.player.poll()
            self.slider.set(self.position)
            self.clock_value.set(time_text(self.position))
            if frame is not None:
                self.frame = frame
                self._paint()
            if self.player.error:
                self.note.configure(text=self.player.error, fg=RED)
                self._pause()
            elif self.position >= self.end_playback:
                self._pause()
        self.timer = self.after(38, self._tick)

    def _paint(self):
        width, height = self.canvas.winfo_width(), self.canvas.winfo_height()
        self.canvas.coords(self.picture, width // 2, height // 2)
        self.canvas.coords(self.preview_hint, width // 2, height // 2)
        if self.frame is not None and min(width, height) > 2:
            frame = self.frame.copy()
            frame.thumbnail((width - 2, height - 2), Image.Resampling.BILINEAR)
            self.photo = ImageTk.PhotoImage(frame, master=self)
            self.canvas.itemconfigure(self.picture, image=self.photo)
            self.canvas.itemconfigure(self.preview_hint, state='hidden')

    def _submit(self):
        self._save_current()
        decisions = {}
        for index, (source, analysis) in enumerate(self.episodes):
            try:
                selected = {kind: self._parse_span(start, end, analysis.duration)
                            for kind, (checked, start, end) in self.drafts[index].items() if checked}
                if selected:
                    validate_removals(selected, analysis.duration)
            except ValueError as error:
                self.show_episode(index)
                self.note.configure(text=str(error), fg=RED)
                return
            decisions[source] = selected
        self._finish(decisions)

    def _finish(self, intervals):
        finish, self.complete = self.complete, None
        self.destroy()
        if finish:
            finish(intervals)

    def destroy(self):
        if self.timer is not None:
            self.after_cancel(self.timer)
            self.timer = None
        if self.thumbnail_job is not None:
            self.after_cancel(self.thumbnail_job)
            self.thumbnail_job = None
        self._pause()
        super().destroy()
        if self.complete:
            finish, self.complete = self.complete, None
            finish(None)
