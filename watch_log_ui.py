from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime
from functools import partial
import tkinter as tk
from tkinter import ttk
from zlib import crc32

from i18n import tr
from publisher_colors import (
    ACCENT, ACCENT_TINT, BORDER, FG, FONT, INPUT_BG, MONO, MUTED, PANEL,
    PANEL2, PANEL3, PINE_TINT, PINE_TEXT, RED, RED_TINT, YELLOW,
)
from ui_widgets import RoundedFrame, rounded_button
from watch_log import WatchEvent, parse_watch_event


FILTERS = (
    ('all', 'Все события'),
    ('publication', 'Публикации'),
    ('queue', 'Очередь'),
    ('error', 'Ошибки'),
)
STATUS_STYLES = {
    'success': ('✓', 'Успешно', PINE_TEXT, PINE_TINT),
    'queue': ('≡', 'Очередь', '#AEC9FF', '#1A2A48'),
    'muted': ('·', 'Ожидание', MUTED, INPUT_BG),
    'error': ('×', 'Ошибка', RED, RED_TINT),
    'warning': ('!', 'Предупреждение', YELLOW, '#32271F'),
    'info': ('·', 'Информация', MUTED, PANEL),
}
PROFILE_COLORS = ('#CDC5FF', '#92E2DA', '#AEC9FF', '#F3CF95', '#F2B6D5')
MIN_LANE_WIDTH = 233
MAX_LANES = 3


@dataclass
class EventGroup:
    event: WatchEvent
    time: str
    account_id: str | None = None
    count: int = 1


def _filter_button(parent, label, variable, value, callback):
    return tk.Radiobutton(
        parent, text=tr(label), variable=variable, value=value, command=callback,
        indicatoron=False, font=(FONT, 9, 'bold'), padx=9, pady=5, takefocus=True,
        bg=PANEL2, fg=FG, activebackground=ACCENT_TINT, activeforeground=FG,
        selectcolor=ACCENT_TINT, bd=0, relief='flat',
        highlightthickness=1, highlightbackground=BORDER, highlightcolor=ACCENT,
        cursor='hand2',
    )


class EventFeed(tk.Frame):
    """Scrollable account activity with independent follow and filter state."""

    def __init__(self, parent, on_scroll, *, show_profile=False):
        super().__init__(parent, bg=INPUT_BG)
        self._on_scroll = on_scroll
        self._show_profile = show_profile
        self._last_row_start = None
        self.kind = 'all'
        self.view = tk.Text(
            self, height=3, width=1, state='disabled', wrap='word',
            bg=INPUT_BG, fg=FG, selectbackground=ACCENT_TINT, selectforeground=FG,
            highlightthickness=0, bd=0, font=(FONT, 9), cursor='xterm',
        )
        self._scroll = ttk.Scrollbar(self, orient='vertical', command=self.view.yview)
        self._scroll.pack(side='right', fill='y')
        self.view.configure(yscrollcommand=self._scroll_changed)
        self.view.pack(side='left', fill='both', expand=True)
        self._style_rows()

    def _style_rows(self):
        self.view.tag_configure(
            'meta', background=PANEL2, lmargin1=9, lmargin2=9, rmargin=8,
            spacing1=4, spacing2=2, spacing3=3, font=(FONT, 8),
        )
        self.view.tag_configure(
            'body', lmargin1=9, lmargin2=9, rmargin=8, spacing1=3, spacing2=2, spacing3=6,
        )
        self.view.tag_configure('time', foreground=MUTED, font=(MONO, 8))
        self.view.tag_configure('repeat', foreground=MUTED, font=(MONO, 8, 'bold'))
        self.view.tag_configure('idle_body', foreground=MUTED)
        self.view.tag_configure('detail', font=(FONT, 9, 'bold'))
        self.view.tag_configure('empty', foreground=MUTED, lmargin1=9, lmargin2=9, rmargin=8, spacing1=10)
        self.view.tag_configure('event_profile', foreground=FG, font=(FONT, 8, 'bold'))
        for tone, (_symbol, _label, fg, bg) in STATUS_STYLES.items():
            self.view.tag_configure(f'status_{tone}', foreground=fg, background=bg, font=(FONT, 8, 'bold'))
            self.view.tag_configure(f'detail_{tone}', foreground=fg)
        self.view.tag_raise('sel')

    def _scroll_changed(self, first, last):
        self._scroll.set(first, last)
        self._on_scroll()

    def at_bottom(self):
        return self.view.yview()[1] >= 0.999

    def jump_to_latest(self):
        self.view.yview_moveto(1.0)

    def _matches(self, event):
        return self.kind in ('all', event.kind)

    def render(self, groups, kind):
        self.kind = kind
        self.view.configure(state='normal')
        self.view.delete('1.0', 'end')
        self._last_row_start = None
        for group in groups:
            if self._matches(group.event):
                self._render_group(group)
        if self._last_row_start is None:
            label = 'Здесь появятся события.' if kind == 'all' else 'Нет событий этого типа.'
            self.view.insert('1.0', tr(label), ('empty',))
        self.view.configure(state='disabled')
        self.jump_to_latest()

    def append(self, group, repeated):
        if not self._matches(group.event):
            return
        following = self.at_bottom()
        self.view.configure(state='normal')
        if self._last_row_start is None:
            self.view.delete('1.0', 'end')
        elif repeated:
            self.view.delete(self._last_row_start, 'end-1c')
        self._render_group(group)
        self.view.configure(state='disabled')
        if following:
            self.jump_to_latest()

    def _render_group(self, group):
        event = group.event
        self._last_row_start = self.view.index('end-1c')
        symbol, label, _fg, _bg = STATUS_STYLES[event.tone]
        meta = ('meta',)
        self.view.insert('end-1c', group.time, meta + ('time',))
        self.view.insert('end-1c', '  ', meta)
        self.view.insert('end-1c', f' {symbol} {tr(label)} ', meta + (f'status_{event.tone}',))
        if group.count > 1:
            self.view.insert('end-1c', f'  ×{group.count}', meta + ('repeat',))
        if self._show_profile and event.profile:
            self.view.insert('end-1c', f'  {event.profile}', meta + ('event_profile',))
        self.view.insert('end-1c', '\n', meta)

        body = ('body', 'idle_body') if event.tone == 'muted' else ('body',)
        detail = body + ('detail', f'detail_{event.tone}')
        end = 0
        for start, stop in event.highlights:
            self.view.insert('end-1c', event.message[end:start], body)
            self.view.insert('end-1c', event.message[start:stop], detail)
            end = stop
        self.view.insert('end-1c', event.message[end:] + '\n', body)


class PendingVideos(tk.Frame):
    """Compact scrollable review controls, with keyboard focus on each video."""

    def __init__(self, parent):
        super().__init__(parent, bg=INPUT_BG)
        self._title = tk.Label(self, bg=INPUT_BG, fg=YELLOW, font=(FONT, 9, 'bold'), anchor='w')
        self._title.pack(fill='x', pady=(3, 4))
        self._scroll = ttk.Scrollbar(self, orient='vertical')
        self._canvas = tk.Canvas(self, bg=INPUT_BG, highlightthickness=0, bd=0, width=1, height=1)
        self._canvas.configure(yscrollcommand=self._scroll.set)
        self._scroll.configure(command=self._canvas.yview)
        self._canvas.pack(side='left', fill='x', expand=True)
        self._cards = tk.Frame(self._canvas, bg=INPUT_BG)
        self._window = self._canvas.create_window(0, 0, window=self._cards, anchor='nw')
        self._cards.bind('<Configure>', self._refresh_extent)
        self._canvas.bind('<Configure>', self._fit)
        self._canvas.bind('<MouseWheel>', self._wheel)
        self._entries = ()
        self._callback = None
        self._remove = None
        self._buttons = []

    def render(self, entries, callback, remove=None):
        self._callback = callback
        has_remove_changed = bool(remove) != bool(self._remove)
        self._remove = remove
        if entries == self._entries and not has_remove_changed:
            return
        self._entries = entries
        for row in self._cards.winfo_children():
            row.destroy()
        self._buttons.clear()
        self._title.configure(text=tr('На одобрении · {0}').format(len(entries)))
        for item_id, filename, detail in entries:
            row = tk.Frame(self._cards, bg=INPUT_BG)
            row.pack(fill='x', pady=(0, 3))
            title = f'{filename}\n{detail}' if detail else filename
            button = tk.Button(
                row, text=title, command=partial(self._open, item_id),
                font=(FONT, 9), anchor='w', justify='left',
                bg=PANEL2, fg=FG, activebackground=PANEL3, activeforeground=FG, bd=0, relief='flat',
                padx=8, pady=4, highlightthickness=1, highlightbackground=BORDER,
                highlightcolor=ACCENT, width=1, takefocus=True, cursor='hand2',
            )
            extra_width = 0
            if remove:
                action = rounded_button(row, tr('Убрать'), partial(self._discard, item_id), 'ghost',
                                        size=8, compact=True)
                action.pack(side='right', padx=(4, 0), anchor='n')
                action.bind('<MouseWheel>', self._wheel)
                action.bind('<FocusIn>', partial(self._see_button, row))
                button.bind('<Delete>', partial(self._discard, item_id))
                extra_width = action.winfo_reqwidth() + 4
            button.configure(wraplength=max(30, self._canvas.winfo_width() - extra_width - 18))
            button.pack(side='left', fill='x', expand=True)
            button.bind('<MouseWheel>', self._wheel)
            button.bind('<FocusIn>', partial(self._see_button, row))
            button.bind('<Return>', lambda _event, control=button: control.invoke())
            self._buttons.append((button, extra_width))
        self._canvas.yview_moveto(0)
        self.after_idle(self._refresh_extent)

    def _open(self, item_id):
        if self._callback:
            self._callback(item_id)

    def _discard(self, item_id, _event=None):
        if self._remove:
            self._remove(item_id)
        return 'break'

    def _fit(self, event):
        self._canvas.itemconfigure(self._window, width=event.width)
        for button, extra_width in self._buttons:
            button.configure(wraplength=max(30, event.width - extra_width - 18))

    def _refresh_extent(self, _event=None):
        height = self._cards.winfo_reqheight()
        self._canvas.configure(height=min(90, height), scrollregion=(0, 0, self._canvas.winfo_width(), height))
        if height > 90 and not self._scroll.winfo_manager():
            self._scroll.pack(side='right', fill='y', before=self._canvas)
        elif height <= 90:
            self._scroll.pack_forget()

    def _wheel(self, event):
        self._canvas.yview_scroll(-1 if event.delta > 0 else 1, 'units')
        return 'break'

    def _see_button(self, button, _event):
        height = max(self._cards.winfo_reqheight(), 1)
        first, last = self._canvas.yview()
        top = button.winfo_y()
        bottom = top + button.winfo_height()
        if top < height * first:
            self._canvas.yview_moveto(top / height)
        elif bottom > height * last:
            self._canvas.yview_moveto((bottom - self._canvas.winfo_height()) / height)


class AccountLane(RoundedFrame):
    def __init__(self, parent, name, channel, on_scroll):
        super().__init__(parent, bg=INPUT_BG, border=BORDER, outer_bg=PANEL, radius=11)
        marker = crc32(name.casefold().encode('utf-8')) % len(PROFILE_COLORS)
        title = tk.Label(self, text=name, bg=INPUT_BG, fg=PROFILE_COLORS[marker],
                         font=(FONT, 11, 'bold'), anchor='w', width=1)
        title.pack(fill='x', padx=10, pady=(9, 0))
        if channel:
            tk.Label(self, text=channel, bg=INPUT_BG, fg=MUTED, font=(FONT, 8),
                     anchor='w', width=1).pack(fill='x', padx=10)

        self._queue_bar = tk.Frame(self, bg=INPUT_BG)
        self._queue_bar.pack(fill='x', padx=10, pady=(8, 3))
        tk.Label(self._queue_bar, text=tr('Очередь Buffer'), bg=INPUT_BG, fg=MUTED,
                 font=(FONT, 8), anchor='w').pack(side='left')
        self.queue_count = tk.Label(self._queue_bar, bg=INPUT_BG, fg='#AEC9FF', font=(MONO, 10, 'bold'))
        self.queue_count.pack(side='right')
        self._meter = tk.Canvas(self, bg=PANEL3, height=3, width=1, bd=0, highlightthickness=0)
        self._meter.pack(fill='x', padx=10)
        self._meter_bar = self._meter.create_rectangle(0, 0, 0, 3, fill='#8EAAEE', outline='')
        self._queue = None, None
        self._meter.bind('<Configure>', self._resize_meter)

        recent = tk.Frame(self, bg=INPUT_BG)
        recent.pack(fill='x', padx=10, pady=(8, 6))
        tk.Label(recent, text=tr('Последние публикации'), bg=INPUT_BG, fg=MUTED,
                 font=(FONT, 8), anchor='w').pack(fill='x')
        self.recent_title = tk.Label(recent, bg=INPUT_BG, fg=FG, font=(FONT, 9, 'bold'),
                                     width=1, height=2, anchor='nw', justify='left')
        self.recent_title.pack(fill='x')
        self._pending = PendingVideos(self)
        self.feed = EventFeed(self, on_scroll)
        self.feed.pack(fill='both', expand=True, padx=(1, 3), pady=(0, 5))

    def _resize_meter(self, _event=None):
        queued, capacity = self._queue
        fraction = min(1, max(0, queued / capacity)) if queued is not None and capacity else 0
        self._meter.coords(self._meter_bar, 0, 0, round(self._meter.winfo_width() * fraction), 3)

    def set_activity(self, queued, capacity, recent_titles):
        self._queue = queued, capacity
        count = '—' if queued is None else str(queued)
        if queued is not None and capacity is not None:
            count += f'/{capacity}'
        self.queue_count.configure(text=count)
        self.recent_title.configure(
            text='\n'.join(recent_titles[:2]) or tr('Нет публикаций'),
            fg=FG if recent_titles else MUTED,
        )
        self._resize_meter()

    def set_pending(self, entries, callback, remove=None):
        self._pending.render(entries, callback, remove)
        if entries:
            self._pending.pack(fill='x', padx=10, pady=(3, 0), before=self._queue_bar)
        else:
            self._pending.pack_forget()


class WatchJournal(tk.Frame):
    def __init__(self, parent):
        super().__init__(parent, bg=PANEL)
        self._raw = []
        self._groups: list[EventGroup] = []
        self._by_account: dict[str | None, list[EventGroup]] = defaultdict(list)
        self._accounts = {}
        self._by_name = {}
        self._activity = {}
        self._live_queue = {}
        self._pending = {}
        self._open_pending = None
        self._remove_pending = None
        self._visible: dict[str, AccountLane] = {}
        self._system_feed = None
        self._filter = tk.StringVar(self, 'all')
        self._scope = tk.StringVar(self, 'accounts')
        self._page_size = MAX_LANES
        self._page_start = 0
        self._system_errors = 0

        toolbar = tk.Frame(self, bg=PANEL)
        toolbar.pack(fill='x', pady=(0, 9))
        for kind, label in FILTERS:
            _filter_button(toolbar, label, self._filter, kind, self._render_filter).pack(side='left', padx=(0, 5))
        self._system_button = _filter_button(toolbar, 'Системные события', self._scope, 'system', self._mount)
        self._system_button.pack(side='right', padx=(5, 0))
        _filter_button(toolbar, 'Аккаунты', self._scope, 'accounts', self._mount).pack(side='right', padx=(5, 0))

        footer = tk.Frame(self, bg=PANEL)
        footer.pack(side='bottom', fill='x', pady=(7, 0))
        self._scroll_status = tk.Label(footer, bg=PANEL, fg=MUTED, font=(FONT, 8))
        self._scroll_status.pack(side='left')
        self.latest_button = rounded_button(
            footer, tr('К последним'), self.jump_to_latest, 'ghost', size=9, compact=True,
        )
        self.latest_button.pack(side='right')
        self._navigation = tk.Frame(footer, bg=PANEL)
        self._previous = rounded_button(
            self._navigation, tr('Предыдущие аккаунты'), partial(self._move_page, -1), 'ghost', size=8, compact=True,
        )
        self._previous.pack(side='left')
        self._page_label = tk.Label(self._navigation, bg=PANEL, fg=MUTED, font=(FONT, 8), padx=5)
        self._page_label.pack(side='left')
        self._next = rounded_button(
            self._navigation, tr('Следующие аккаунты'), partial(self._move_page, 1), 'ghost', size=8, compact=True,
        )
        self._next.pack(side='left')

        self._board = tk.Frame(self, bg=PANEL)
        self._board.pack(fill='both', expand=True)
        self._board.grid_propagate(False)
        self._board.grid_rowconfigure(0, weight=1)
        self._board.bind('<Configure>', self._resize)
        self._mount()

    def set_accounts(self, accounts):
        values = {profile_id: (name, channel) for profile_id, name, channel in accounts}
        if values == self._accounts and tuple(values) == tuple(self._accounts):
            return
        self._accounts = values
        self._by_name = {name.casefold(): profile_id for profile_id, (name, _) in values.items()}
        self._by_account.clear()
        for group in self._groups:
            event = group.event
            if group.account_id is None:
                group.account_id = self._by_name.get(event.profile.casefold())
            self._by_account[group.account_id].append(group)
            if group.account_id and event.queue:
                self._live_queue[group.account_id] = event.queue
        self._system_errors = sum(
            group.event.kind == 'error' and group.account_id not in values for group in self._groups
        )
        self._update_system_badge()
        self._mount()

    def set_activity(self, rows):
        values = {profile_id: (queued, capacity, tuple(titles)) for profile_id, queued, capacity, titles in rows}
        if values == self._activity:
            return
        self._activity = values
        for profile_id, lane in self._visible.items():
            self._display_activity(profile_id, lane)

    def set_pending(self, entries, open_item, remove_item=None):
        values = defaultdict(list)
        for profile_id, item_id, filename, detail in entries:
            values[profile_id].append((item_id, filename, detail))
        updated = {profile_id: tuple(items) for profile_id, items in values.items()}
        if updated == self._pending and open_item == self._open_pending and remove_item == self._remove_pending:
            return
        self._pending = updated
        self._open_pending = open_item
        self._remove_pending = remove_item
        for profile_id, lane in self._visible.items():
            self._display_pending(profile_id, lane)

    def _display_activity(self, profile_id, lane):
        queued, capacity, titles = self._activity.get(profile_id, (None, None, ()))
        queued, capacity = self._live_queue.get(profile_id, (queued, capacity))
        lane.set_activity(queued, capacity, titles)

    def _display_pending(self, profile_id, lane):
        callback = partial(self._open_pending, profile_id) if self._open_pending else None
        remove = partial(self._remove_pending, profile_id) if self._remove_pending else None
        lane.set_pending(self._pending.get(profile_id, ()) if callback else (), callback, remove)

    def _resize(self, event):
        page_size = min(MAX_LANES, max(1, (event.width + 7) // MIN_LANE_WIDTH))
        if self._page_size != page_size:
            self._page_size = page_size
            self._mount()

    def _move_page(self, direction):
        self._page_start += direction * self._page_size
        self._mount()

    def _mount(self):
        for child in self._board.winfo_children():
            child.destroy()
        self._visible.clear()
        self._system_feed = None
        for column in range(MAX_LANES):
            self._board.grid_columnconfigure(column, weight=0, uniform='')

        ids = list(self._accounts)
        maximum_start = (len(ids) - 1) // self._page_size * self._page_size if ids else 0
        self._page_start = min(maximum_start, max(0, self._page_start))
        self._page_start = self._page_start // self._page_size * self._page_size
        show_system = self._scope.get() == 'system' or not ids
        self._navigation.pack_forget()
        if show_system:
            self._board.grid_columnconfigure(0, weight=1)
            self._system_feed = EventFeed(self._board, self._update_scroll_status, show_profile=True)
            self._system_feed.grid(row=0, column=0, sticky='nsew')
        else:
            end = min(len(ids), self._page_start + self._page_size)
            for column, profile_id in enumerate(ids[self._page_start:end]):
                self._board.grid_columnconfigure(column, weight=1, uniform='watch_lane')
                name, channel = self._accounts[profile_id]
                lane = AccountLane(self._board, name, channel, self._update_scroll_status)
                lane.grid(row=0, column=column, sticky='nsew', padx=(0, 0 if self._page_start + column == end - 1 else 7))
                self._visible[profile_id] = lane
                self._display_activity(profile_id, lane)
                self._display_pending(profile_id, lane)
            if len(ids) > self._page_size:
                self._previous.state(['!disabled'] if self._page_start else ['disabled'])
                self._next.state(['!disabled'] if end < len(ids) else ['disabled'])
                self._page_label.configure(text=tr('Аккаунты {0}–{1} из {2}').format(self._page_start + 1, end, len(ids)))
                self._navigation.pack(side='right', padx=6)
        self._render_filter()

    def _feeds(self):
        if self._system_feed is not None:
            return (self._system_feed,)
        return tuple(lane.feed for lane in self._visible.values())

    def _update_scroll_status(self):
        following = all(feed.at_bottom() for feed in self._feeds())
        self.latest_button.state(['disabled'] if following else ['!disabled'])
        self._scroll_status.configure(text=tr('Автопрокрутка') if following else tr('Просмотр истории'))

    def _update_system_badge(self):
        label = tr('Системные события')
        if self._system_errors:
            label += f' · {self._system_errors}'
        self._system_button.configure(text=label, fg=RED if self._system_errors else FG)

    def _render_filter(self):
        kind = self._filter.get()
        if self._system_feed is not None:
            groups = (group for group in self._groups if group.account_id not in self._accounts)
            self._system_feed.render(groups, kind)
        for profile_id, lane in self._visible.items():
            lane.feed.render(self._by_account[profile_id], kind)
        self._update_scroll_status()

    def jump_to_latest(self):
        for feed in self._feeds():
            feed.jump_to_latest()

    def raw_text(self):
        return ''.join(self._raw)

    def clear(self):
        self._raw.clear()
        self._groups.clear()
        self._by_account.clear()
        self._live_queue.clear()
        self._system_errors = 0
        self._update_system_badge()
        for profile_id, lane in self._visible.items():
            self._display_activity(profile_id, lane)
        self._render_filter()

    def set_filter(self, kind):
        self._filter.set(kind)
        self._render_filter()

    def append(self, raw):
        self._raw.append(raw)
        now = datetime.now().strftime('%H:%M:%S')
        for line in (raw,) if raw.startswith('[') else raw.splitlines():
            if not line.strip(' ─\r\n\t'):
                continue
            event = parse_watch_event(line)
            if event.message:
                self._append_event(event, now)

    def _append_event(self, event, now):
        profile_id = self._by_name.get(event.profile.casefold())
        groups = self._by_account[profile_id]
        last = groups[-1] if groups else None
        repeated = bool(last and event.repeat_key and last.event.repeat_key == event.repeat_key)
        if repeated and profile_id is None:
            repeated = last is self._last_system_group()
        if repeated:
            last.count += 1
            last.time = event.time or now
            group = last
        else:
            group = EventGroup(event, event.time or now, profile_id)
            groups.append(group)
            self._groups.append(group)
            if profile_id is None and event.kind == 'error':
                self._system_errors += 1
                self._update_system_badge()

        if profile_id and event.queue:
            self._live_queue[profile_id] = event.queue
        if profile_id in self._visible:
            lane = self._visible[profile_id]
            if event.queue:
                self._display_activity(profile_id, lane)
            lane.feed.append(group, repeated)
        elif profile_id is None and self._system_feed is not None:
            self._system_feed.append(group, repeated)

    def _last_system_group(self):
        return next((group for group in reversed(self._groups) if group.account_id not in self._accounts), None)
