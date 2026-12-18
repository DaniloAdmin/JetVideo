from __future__ import annotations

from dataclasses import dataclass
import tkinter as tk
from tkinter import font as tkfont

from i18n import tr
from publisher_colors import ACCENT, ACCENT_BORDER, ACCENT_TINT, BORDER, FG, FONT, MUTED, PANEL, PANEL2, PANEL3


@dataclass
class ListEntry:
    values: tuple
    tags: tuple[str, ...]


class CardList(tk.Canvas):
    """A flat, keyboard-selectable list that draws only the cards in view."""

    def __init__(self, parent, *, columns, title=None, detail=None, tags=(), metrics=(),
                 selectmode='browse', height=5, title_lines=1, empty_text=None):
        self._columns = tuple(columns)
        self._title = title or self._columns[0]
        self._badges = tuple(tags)
        self._metrics = tuple(metrics)
        excluded = (self._title, *self._badges, *self._metrics)
        self._details = tuple(col for col in self._columns if col not in excluded) if detail is None else tuple(detail)
        self._title_lines = title_lines
        self._selectmode = selectmode
        self._empty_text = tr('Нет записей') if empty_text is None else empty_text
        self._headings = {}
        self._styles = {}
        self._items: dict[str, ListEntry] = {}
        self._order: list[str] = []
        self._indices: dict[str, int] = {}
        self._next_id = 0
        self._selection: set[str] = set()
        self._focus_id = ''
        self._anchor_id = ''
        self._draw_task = None
        self._scrollbar_set = None
        self._region_dirty = True
        self._title_font = tkfont.Font(parent, family=FONT, size=10, weight='bold')
        self._small_font = tkfont.Font(parent, family=FONT, size=9)
        self._badge_font = tkfont.Font(parent, family=FONT, size=8, weight='bold')
        self._title_height = self._title_font.metrics('linespace')
        self._small_height = self._small_font.metrics('linespace')
        self._gap = max(4, self._small_height // 4)
        self._padding = max(7, self._small_height // 2)
        self._stride = self._height_for(4)
        super().__init__(parent, width=1, height=height * self._stride, bg=PANEL,
                         bd=0, highlightthickness=0, takefocus=selectmode != 'none',
                         cursor='hand2' if selectmode != 'none' else '')
        super().configure(yscrollcommand=self._scroll_changed)
        self.bind('<Configure>', self._resized)
        self.bind('<Destroy>', self._cancel_render)
        self.bind('<Button-1>', self._click)
        self.bind('<MouseWheel>', self._wheel)
        self.bind('<Button-4>', lambda _event: self._scroll_rows(-1))
        self.bind('<Button-5>', lambda _event: self._scroll_rows(1))
        for key in ('Up', 'Down', 'Home', 'End', 'Prior', 'Next', 'space'):
            self.bind(f'<KeyPress-{key}>', self._key)
        self.bind('<FocusIn>', self._schedule_render)
        self.bind('<FocusOut>', self._schedule_render)
        self._schedule_render()

    def _height_for(self, metrics_per_row):
        metric_rows = (len(self._metrics) + metrics_per_row - 1) // metrics_per_row
        height = self._title_height * self._title_lines + 2 * self._padding + self._gap
        if self._details:
            height += self._small_height + self._gap
        return height + metric_rows * (self._small_height + 2 * self._gap)

    def configure(self, cnf=None, **kwargs):
        if 'yscrollcommand' in kwargs:
            self._scrollbar_set = kwargs.pop('yscrollcommand')
            self._notify_scrollbar()
        return super().configure(cnf, **kwargs)

    config = configure

    def heading(self, column, **kwargs):
        if 'text' in kwargs:
            self._headings[column] = kwargs['text']
            self._schedule_render()

    def tag_configure(self, tag, **kwargs):
        self._styles.setdefault(tag, {}).update(kwargs)
        self._schedule_render()

    def get_children(self):
        return tuple(self._order)

    def exists(self, iid):
        return str(iid) in self._items

    def insert(self, parent, index, iid=None, *, values=(), tags=()):
        if parent:
            raise ValueError('CardList accepts only top-level items')
        if iid is None:
            while iid is None or iid in self._items:
                self._next_id += 1
                iid = f'I{self._next_id:03X}'
        iid = str(iid)
        if iid in self._items:
            raise ValueError(f'Duplicate list item: {iid}')
        self._items[iid] = ListEntry(tuple(values), self._ids(tags))
        if index == 'end':
            self._indices[iid] = len(self._order)
            self._order.append(iid)
        else:
            self._order.insert(int(index), iid)
            self._indices = {key: i for i, key in enumerate(self._order)}
        self._region_dirty = True
        self._schedule_render()
        return iid

    def delete(self, *items):
        removed = set(map(str, items))
        if not removed:
            return
        for iid in removed:
            self._items.pop(iid, None)
        self._order = [iid for iid in self._order if iid not in removed]
        self._indices = {iid: i for i, iid in enumerate(self._order)}
        if self._focus_id in removed:
            self._focus_id = ''
        if self._anchor_id in removed:
            self._anchor_id = ''
        if removed & self._selection:
            self._set_selection(self._selection - removed)
        self._region_dirty = True
        self._schedule_render()

    @staticmethod
    def _ids(items):
        return (items,) if isinstance(items, str) else tuple(map(str, items))

    def item(self, iid, option=None, **kwargs):
        entry = self._items[str(iid)]
        if kwargs:
            if 'values' in kwargs:
                entry.values = tuple(kwargs['values'])
            if 'tags' in kwargs:
                entry.tags = self._ids(kwargs['tags'])
            self._schedule_render()
        elif option:
            return getattr(entry, option)
        else:
            return {'values': entry.values, 'tags': entry.tags}

    def set(self, iid, column, value=None):
        entry = self._items[str(iid)]
        index = self._columns.index(column)
        if value is None:
            return entry.values[index] if index < len(entry.values) else ''
        updated = list(entry.values)
        updated.extend([''] * (len(self._columns) - len(updated)))
        updated[index] = value
        entry.values = tuple(updated)
        self._schedule_render()

    def selection(self):
        return tuple(sorted(self._selection, key=self._indices.__getitem__))

    def _set_selection(self, selected):
        if selected != self._selection:
            self._selection = selected
            self.event_generate('<<TreeviewSelect>>', when='tail')
            self._schedule_render()

    def selection_set(self, items=(), *extra):
        selected = self._ids(items) + tuple(map(str, extra))
        self._set_selection({iid for iid in selected if iid in self._items})

    def selection_remove(self, items=(), *extra):
        self._set_selection(self._selection - set(self._ids(items)) - set(map(str, extra)))

    def focus(self, iid=None):
        if iid is None:
            return self._focus_id
        self._focus_id = str(iid) if str(iid) in self._items else ''
        self._schedule_render()

    def _ensure_region(self):
        if not self._region_dirty:
            return
        width = max(1, self.winfo_width())
        self._metrics_per_row = max(1, (width - 4 * self._padding) // (9 * self._small_height))
        self._stride = self._height_for(self._metrics_per_row)
        height = max(self.winfo_height(), len(self._order) * self._stride + self._gap)
        self._region_dirty = False
        super().configure(scrollregion=(0, 0, width, height))

    def yview(self, *args):
        self._ensure_region()
        return super().yview(*args)

    def yview_moveto(self, fraction):
        self._ensure_region()
        super().yview_moveto(fraction)

    def _notify_scrollbar(self):
        if self._scrollbar_set is not None:
            self._scrollbar_set(*self.yview())

    def _scroll_changed(self, first, last):
        if self._scrollbar_set is not None:
            self._scrollbar_set(first, last)
        self._schedule_render()

    def _scroll_rows(self, rows):
        self._ensure_region()
        height = self._document_height()
        self.yview_moveto((self.canvasy(0) + rows * self._stride) / height)
        return 'break'

    def _document_height(self):
        return max(1, self.winfo_height(), len(self._order) * self._stride + self._gap)

    def see(self, iid):
        self._ensure_region()
        y = self._indices[str(iid)] * self._stride
        top = self.canvasy(0)
        height = self.winfo_height()
        if y < top or y + self._stride > top + height:
            target = y if y < top else y + self._stride - height
            self.yview_moveto(target / self._document_height())

    def bbox(self, iid):
        if not self.exists(iid):
            return ''
        self._ensure_region()
        y = self._indices[str(iid)] * self._stride - round(self.canvasy(0))
        if y + self._stride <= 0 or y >= self.winfo_height():
            return ''
        return self._gap, y, self.winfo_width() - 2 * self._gap, self._stride - self._gap

    def _row_at(self, x, y):
        self._ensure_region()
        index, offset = divmod(int(self.canvasy(y)), self._stride)
        if 0 <= index < len(self._order) and self._gap <= x < self.winfo_width() - self._gap:
            if self._gap <= offset < self._stride:
                return self._order[index]
        return ''

    def identify_region(self, x, y):
        return 'cell' if self._row_at(x, y) else 'nothing'

    def _click(self, event):
        iid = self._row_at(event.x, event.y)
        if iid and self._selectmode != 'none':
            self.focus_set()
            self._choose(iid, event.state)

    def _wheel(self, event):
        if event.delta:
            return self._scroll_rows(-int(event.delta / abs(event.delta)) * max(1, abs(event.delta) // 120))

    def _choose(self, iid, state, *, keyboard=False):
        self.focus(iid)
        extended = self._selectmode == 'extended'
        shift, control = state & 1, state & 4
        if extended and shift and self._anchor_id in self._indices:
            low, high = sorted((self._indices[self._anchor_id], self._indices[iid]))
            block = set(self._order[low:high + 1])
            self._set_selection(self._selection | block if control else block)
        elif extended and control:
            if not keyboard:
                self._anchor_id = iid
                self._set_selection(self._selection ^ {iid})
        else:
            self._anchor_id = iid
            self._set_selection({iid})

    def _key(self, event):
        if not self._order or self._selectmode == 'none':
            return 'break'
        old = self._indices.get(self._focus_id, -1)
        page = max(1, self.winfo_height() // self._stride - 1)
        target = {'Up': old - 1, 'Down': old + 1, 'Home': 0, 'End': len(self._order) - 1,
                  'Prior': old - page, 'Next': old + page, 'space': old}[event.keysym]
        iid = self._order[max(0, min(len(self._order) - 1, target))]
        self._choose(iid, event.state, keyboard=event.keysym != 'space')
        self.see(iid)
        return 'break'

    def _resized(self, _event):
        self._region_dirty = True
        self._schedule_render()

    def _cancel_render(self, _event):
        if self._draw_task is not None:
            self.after_cancel(self._draw_task)
            self._draw_task = None

    def _schedule_render(self, _event=None):
        if self._draw_task is None:
            self._draw_task = self.after_idle(self._render)

    def _render(self):
        self._draw_task = None
        self._ensure_region()
        super().delete('card')
        width, height = self.winfo_width(), self.winfo_height()
        top = max(0, int(self.canvasy(0)) // self._stride)
        if not self._order:
            if self._empty_text:
                self.create_text(width / 2, max(20, height / 2), text=self._empty_text,
                                 fill=MUTED, font=self._small_font, tags='card', width=max(1, width - 24))
            return
        displayed = height // self._stride + 2
        if width > 30:
            for index in range(top, min(top + displayed, len(self._order))):
                self._draw_card(self._order[index], width, index * self._stride + self._gap)

    def _rounded(self, x, y, right, bottom, *, radius, fill, outline=''):
        points = (
            x, y+radius, x, y+radius, x, y, x+radius, y, right-radius, y,
            right, y, right, y+radius, right, bottom-radius, right, bottom,
            right-radius, bottom, x+radius, bottom, x, bottom, x, bottom-radius,
        )
        self.create_polygon(points, smooth=True, splinesteps=12, fill=fill, outline=outline, tags='card')

    @staticmethod
    def _fit(text, font, width, *, suffix='…'):
        if font.measure(text) <= width:
            return text
        low, high = 0, len(text)
        while low < high:
            midpoint = (low + high + 1) // 2
            if font.measure(text[:midpoint] + suffix) <= width:
                low = midpoint
            else:
                high = midpoint - 1
        return text[:low].rstrip() + suffix if width >= font.measure(suffix) else ''

    def _draw_title(self, x, y, title, width, color):
        remaining = title
        for index in range(self._title_lines):
            last = index + 1 == self._title_lines
            piece = self._fit(remaining, self._title_font, width, suffix='…' if last else '')
            if not last and len(piece) < len(remaining) and ' ' in piece:
                piece = piece.rsplit(' ', 1)[0]
            if piece:
                self.create_text(x, y + index * self._title_height, text=piece, fill=color,
                                 font=self._title_font, anchor='nw', tags='card')
            if len(piece) >= len(remaining):
                break
            remaining = remaining[len(piece):].lstrip()

    def _draw_card(self, iid, width, y):
        entry = self._items[iid]
        data = {column: ' '.join(str(value).split()) for column, value in zip(self._columns, entry.values)
                if value is not None and value != ''}
        x, right = self._gap, width - self._gap - 1
        selected = iid in self._selection
        active = iid == self._focus_id and self.focus_get() is self and self._selectmode != 'none'
        self._rounded(x, y, right, y + self._stride - self._gap, radius=8,
                      fill=ACCENT_TINT if selected else PANEL2,
                      outline=ACCENT if active else ACCENT_BORDER if selected else PANEL2)
        left, end = x + self._padding, right - self._padding
        y += self._padding
        badges = [data[key] for key in self._badges if key in data]
        max_badge = max(18, (end - left) // (2 * max(1, len(badges))))
        cursor = end
        for index, text in reversed(list(enumerate(badges))):
            text = self._fit(text, self._badge_font, max_badge - 2 * self._gap)
            if not text:
                continue
            tag_width = self._badge_font.measure(text) + 2 * self._gap
            self._rounded(cursor - tag_width, y, cursor, y + self._title_height, radius=7,
                          fill=PANEL3 if index else ACCENT_TINT)
            self.create_text(cursor - tag_width / 2, y + self._title_height / 2, text=text,
                             fill=MUTED if index else '#CDC5FF', font=self._badge_font, tags='card')
            cursor -= tag_width + self._gap
        color = next((self._styles[tag]['foreground'] for tag in entry.tags
                      if 'foreground' in self._styles.get(tag, {})), FG)
        self._draw_title(left, y, data.get(self._title, '—'), max(1, cursor - left), color)
        y += self._title_height * self._title_lines
        if self._details:
            details = '  ·  '.join(self._field(key, data[key]) for key in self._details if key in data)
            self.create_text(left, y + self._gap, text=self._fit(details, self._small_font, end - left),
                             fill=MUTED, font=self._small_font, anchor='nw', tags='card')
            y += self._small_height + self._gap
        step = max(1, (end - left) // max(1, min(len(self._metrics), self._metrics_per_row)))
        for index, key in enumerate(self._metrics):
            row, col = divmod(index, self._metrics_per_row)
            field_y = y + self._gap + row * (self._small_height + 2 * self._gap)
            field_x = left + col * step
            text = self._fit(self._field(key, data.get(key, '—')), self._small_font, step - self._gap)
            self.create_text(field_x, field_y, text=text, fill='#BCCEFF', font=self._small_font,
                             anchor='nw', tags='card')

    def _field(self, key, value):
        label = self._headings.get(key)
        return f'{label}  {value}' if label else value
