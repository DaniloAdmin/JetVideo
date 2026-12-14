from __future__ import annotations

from collections import OrderedDict
from functools import lru_cache
import tkinter as tk
from tkinter import font as tkfont, ttk
from weakref import WeakKeyDictionary

from PIL import Image, ImageDraw, ImageTk

from i18n import tr
from publisher_colors import (
    ACCENT,
    ACCENT_BORDER,
    ACCENT_HOVER,
    ACCENT_TINT,
    BG,
    BORDER,
    FG,
    FONT,
    GREEN,
    INPUT_BG,
    MONO,
    MUTED,
    ON_ACCENT,
    PANEL,
    PANEL2,
    PANEL3,
    PINE,
    PINE_BORDER,
    PINE_HOVER,
    PINE_TEXT,
    PINE_TINT,
    RED,
    RED_TINT,
    SIDEBAR,
)


def dark_window_caption(window):
    if window.tk.call('tk', 'windowingsystem') != 'win32':
        return
    from ctypes import POINTER, WinDLL, byref, sizeof
    from ctypes.wintypes import DWORD, HWND, LONG

    try:
        set_attribute = WinDLL('dwmapi').DwmSetWindowAttribute
    except (AttributeError, OSError):
        return
    set_attribute.argtypes = (HWND, DWORD, POINTER(DWORD), DWORD)
    set_attribute.restype = LONG
    frame = int(window.wm_frame(), 0)

    dark_mode = DWORD(1)
    if set_attribute(frame, 20, byref(dark_mode), sizeof(dark_mode)) != 0:
        set_attribute(frame, 19, byref(dark_mode), sizeof(dark_mode))
    for attribute, color in ((34, BORDER), (35, SIDEBAR), (36, FG)):
        value = DWORD(int.from_bytes(bytes.fromhex(color[1:]), 'little'))
        set_attribute(frame, attribute, byref(value), sizeof(value))
from ui_icons import icon
from ui_motion import ColorTween, PulseLoop, lerp_color


_TK_IMAGE_CACHE: WeakKeyDictionary[tk.Misc, OrderedDict] = WeakKeyDictionary()


def _root_cache(widget: tk.Misc) -> OrderedDict:
    top = widget.winfo_toplevel()
    cache = _TK_IMAGE_CACHE.get(top)
    if cache is None:
        cache = OrderedDict()
        _TK_IMAGE_CACHE[top] = cache
    return cache


def _photo_from_pil(widget: tk.Misc, key: tuple, builder):
    cache = _root_cache(widget)
    photo = cache.get(key)
    if photo is None:
        photo = ImageTk.PhotoImage(builder(), master=widget)
        cache[key] = photo
        if len(cache) > 192:
            cache.popitem(last=False)
    else:
        cache.move_to_end(key)
    return photo


@lru_cache(maxsize=256)
def _rounded_box_pil(width: int, height: int, radius: int, fill: str, border: str, outer: str, border_width: int = 1):
    scale = 4
    w, h, r = max(8, width) * scale, max(8, height) * scale, max(2, radius) * scale
    bw = max(1, border_width) * scale
    img = Image.new('RGBA', (w, h), outer)
    draw = ImageDraw.Draw(img)
    draw.rounded_rectangle(
        (0, 0, w - 1, h - 1),
        radius=r,
        fill=fill,
        outline=border if border else None,
        width=bw if border else 0,
    )
    return img.resize((max(8, width), max(8, height)), Image.Resampling.LANCZOS)


@lru_cache(maxsize=256)
def _corner_pils(radius: int, fill: str, border: str, outer: str):
    r = max(4, radius)
    box_size = r * 2 + 6
    full = _rounded_box_pil(box_size, box_size, r, fill, border, outer, 1)
    return (
        full.crop((0, 0, r, r)),
        full.crop((box_size - r, 0, box_size, r)),
        full.crop((0, box_size - r, r, box_size)),
        full.crop((box_size - r, box_size - r, box_size, box_size)),
    )


def rounded_rect_photo(widget: tk.Misc, width: int, height: int, radius: int, fill: str, border: str, outer: str, border_width: int = 1):
    key = ('rbox', width, height, radius, fill, border, outer, border_width)
    return _photo_from_pil(widget, key, lambda: _rounded_box_pil(width, height, radius, fill, border, outer, border_width))


def brand_logo(master: tk.Misc, size: int = 36) -> ImageTk.PhotoImage:
    def build():
        scale = 4
        s = size * scale
        img = Image.new('RGBA', (s, s), (0, 0, 0, 0))
        draw = ImageDraw.Draw(img)
        draw.rounded_rectangle((2, 2, s - 3, s - 3), radius=10 * scale, fill=ACCENT_TINT, outline=ACCENT, width=2 * scale)
        draw.rounded_rectangle((5 * scale, 5 * scale, s - 5 * scale - 1, s - 5 * scale - 1),
                               radius=7 * scale, fill=ACCENT)
        # Draw crisp stylized J
        stroke = max(4, round(3.4 * scale))
        cx = s * 0.54
        top_y = s * 0.28
        bot_y = s * 0.66
        draw.line([(cx, top_y), (cx, bot_y - 4 * scale)], fill=ON_ACCENT, width=stroke)
        draw.arc((cx - 10 * scale, bot_y - 10 * scale, cx, bot_y + 1 * scale), start=0, end=165, fill=ON_ACCENT, width=stroke)
        # Small pine-green live spark dot in top-right of icon
        dot_r = 2.6 * scale
        dx, dy = s * 0.77, s * 0.24
        draw.ellipse((dx - dot_r, dy - dot_r, dx + dot_r, dy + dot_r), fill=PINE_TEXT)
        return img.resize((size, size), Image.Resampling.LANCZOS)

    return _photo_from_pil(master, ('brand_logo', size), build)


def toggle_icons(master: tk.Misc, *, outer_bg: str = PANEL, accent: str = PINE, accent_dot: str = FG):
    """Returns (off_photo, on_photo) rounded toggle switch images for tk.Checkbutton."""

    def build_switch(active: bool):
        scale = 4
        w, h = 34, 18
        sw, sh = w * scale, h * scale
        img = Image.new('RGBA', (sw, sh), outer_bg)
        draw = ImageDraw.Draw(img)
        track_fill = accent if active else '#192236'
        track_border = PINE_TEXT if active and accent == PINE else (ACCENT_HOVER if active else '#2E3C5B')
        draw.rounded_rectangle((scale, scale, sw - scale - 1, sh - scale - 1),
                               radius=(sh - 2 * scale) // 2,
                               fill=track_fill, outline=track_border, width=scale)
        pad = 3.5 * scale
        knob_d = sh - 2 * pad
        kx = (sw - pad - knob_d) if active else pad
        knob_color = accent_dot if active else MUTED
        draw.ellipse((kx, pad, kx + knob_d, pad + knob_d), fill=knob_color)
        return img.resize((w, h), Image.Resampling.LANCZOS)

    off_img = _photo_from_pil(master, ('toggle', outer_bg, accent, False), lambda: build_switch(False))
    on_img = _photo_from_pil(master, ('toggle', outer_bg, accent, True), lambda: build_switch(True))
    return off_img, on_img


def button_palette(kind: str) -> tuple[str, str, str, str]:
    """Returns (bg, hover_bg, fg, border) for a semantic button kind."""
    return {
        'primary': (ACCENT, ACCENT_HOVER, ON_ACCENT, ACCENT_HOVER),
        'pine': (PINE, PINE_HOVER, FG, PINE_TEXT),
        'pine_subtle': (PINE_TINT, '#0B3A35', PINE_TEXT, PINE_BORDER),
        'accent_subtle': (ACCENT_TINT, PANEL3, '#DCD6FF', ACCENT_BORDER),
        'normal': (PANEL2, PANEL3, FG, BORDER),
        'ghost': (PANEL, PANEL2, FG, BORDER),
        'danger': (RED_TINT, '#471F30', RED, '#7D2F45'),
    }[kind]


class RoundedButton(ttk.Button):
    def cget(self, key):
        value = super().cget(key)
        return str(value) if key == 'state' else value

    __getitem__ = cget


def rounded_button(parent, text, command, kind='normal', *, glyph=None, size=10, compact=False):
    style = ttk.Style(parent)
    root = parent._root()
    element = f'JetVideo.{kind}.surface'
    bg, hover, fg, border = button_palette(kind)
    if element not in style.element_names():
        def surface(fill, edge):
            return rounded_rect_photo(root, 28, 28, 9, fill, edge, '#00000000')

        images = [surface(bg, border), surface(INPUT_BG, BORDER), surface(hover, ACCENT_HOVER),
                  surface(hover, border), surface(bg, ACCENT_HOVER)]
        if not hasattr(root, '_button_images'):
            root._button_images = {}
        root._button_images[element] = images
        normal, disabled, pressed, hot, focused = images
        style.element_create(element, 'image', normal, ('disabled', disabled), ('pressed', pressed),
                             ('focus', focused), ('active', hot), border=10, padding=3, sticky='nswe')
    name = f'JetVideo.{kind}.{size}.{int(compact)}.TButton'
    style.layout(name, [(element, {'sticky': 'nswe', 'children': [
        ('Button.padding', {'sticky': 'nswe', 'children': [('Button.label', {'sticky': 'nswe'})]})
    ]})])
    style.configure(name, font=(FONT, size, 'bold'), foreground=fg,
                    padding=(7, 4) if compact else (13, 8), justify='center', anchor='center')
    style.map(name, foreground=[('disabled', MUTED)])
    button = RoundedButton(parent, text=text, command=command, style=name, width=0,
                           takefocus=True, cursor='hand2', state='normal')
    if glyph:
        button.icon = icon(button, glyph, fg, 16)
        button.configure(image=button.icon, compound='left')
    return button


def switch_button(parent, text, variable, command=None, *, size=9):
    bg = parent.cget('bg')
    off, on = toggle_icons(parent, outer_bg=bg)
    button = tk.Checkbutton(parent, text=text, variable=variable, command=command,
                            image=off, selectimage=on, compound='left', bg=bg, fg=FG,
                            activebackground=bg, activeforeground=FG, disabledforeground=MUTED,
                            indicatoron=False, selectcolor=bg, relief='flat', borderwidth=0,
                            highlightthickness=1, highlightbackground=bg, highlightcolor=ACCENT,
                            font=(FONT, size), padx=4, pady=4, anchor='w', takefocus=True)
    button._toggle_imgs = (off, on)
    return button


def bind_hover_fade(button: tk.Button, base_bg: str, hover_bg: str, *,
                      base_fg: str | None = None, hover_fg: str | None = None,
                      border_widget: RoundedFrame | None = None,
                      base_border: str | None = None, hover_border: str | None = None,
                      active_check=None):
    """Attaches smooth RGB hover fade via ColorTween to any tk.Button."""
    tween = ColorTween(button, duration=0.14)
    button._hover_tween = tween

    def apply(t: float):
        if active_check is not None and active_check():
            return
        bg = lerp_color(base_bg, hover_bg, t)
        kwargs = {'bg': bg}
        if base_fg and hover_fg:
            kwargs['fg'] = lerp_color(base_fg, hover_fg, t)
        button.configure(**kwargs)
        if border_widget is not None:
            bdr = lerp_color(base_border or base_bg, hover_border or hover_bg, t)
            border_widget.set_colors(bg=bg, border=bdr)

    def on_enter(_e):
        if str(button.cget('state')) != 'disabled':
            tween.animate_to(1.0, apply)

    def on_leave(_e):
        if str(button.cget('state')) != 'disabled':
            tween.animate_to(0.0, apply)

    button.bind('<Enter>', on_enter, add='+')
    button.bind('<Leave>', on_leave, add='+')
    return tween


class RoundedFrame(tk.Frame):
    """Real tk.Frame with anti-aliased rounded corners and crisp 1px border."""

    def __init__(self, parent, *, bg: str = PANEL, border: str = BORDER,
                 outer_bg: str | None = None, radius: int = 12, **kwargs):
        self._fill = bg
        self._border = border
        self._outer_bg = outer_bg if outer_bg is not None else parent.cget('bg')
        self._radius = radius
        kwargs.pop('highlightthickness', None)
        kwargs.pop('highlightbackground', None)
        kwargs.pop('bd', None)
        kwargs.pop('borderwidth', None)
        super().__init__(parent, bg=self._fill, bd=0, highlightthickness=0, **kwargs)
        self._corners = [
            tk.Label(self, bd=0, highlightthickness=0, takefocus=0, bg=self._outer_bg)
            for _ in range(4)
        ]
        self._edges = [
            tk.Frame(self, bd=0, highlightthickness=0, takefocus=0, bg=self._border)
            for _ in range(4)
        ]
        self._last_size = (0, 0)
        self._apply_corner_art()
        self._corners[0].place(relx=0.0, rely=0.0, anchor='nw', bordermode='ignore')
        self._corners[1].place(relx=1.0, rely=0.0, anchor='ne', bordermode='ignore')
        self._corners[2].place(relx=0.0, rely=1.0, anchor='sw', bordermode='ignore')
        self._corners[3].place(relx=1.0, rely=1.0, anchor='se', bordermode='ignore')
        self.bind('<Configure>', self._on_configure, add='+')

    def _apply_corner_art(self):
        pils = _corner_pils(self._radius, self._fill, self._border or self._fill, self._outer_bg)
        for index, (corner, pil_img) in enumerate(zip(self._corners, pils)):
            key = ('corner', index, self._radius, self._fill, self._border, self._outer_bg)
            photo = _photo_from_pil(self, key, lambda img=pil_img: img)
            corner._photo = photo
            corner.configure(image=photo, bg=self._outer_bg)
        edge_color = self._border or self._fill
        for edge in self._edges:
            edge.configure(bg=edge_color)

    def _on_configure(self, event):
        w, h = event.width, event.height
        if w < 4 or h < 4:
            return
        r = min(self._radius, w // 2, h // 2)
        span_w = max(0, w - 2 * r)
        span_h = max(0, h - 2 * r)
        self._edges[0].place(x=r, y=0, width=span_w, height=1, bordermode='ignore')
        self._edges[1].place(x=r, y=h - 1, width=span_w, height=1, bordermode='ignore')
        self._edges[2].place(x=0, y=r, width=1, height=span_h, bordermode='ignore')
        self._edges[3].place(x=w - 1, y=r, width=1, height=span_h, bordermode='ignore')
        if (w, h) != self._last_size:
            self._last_size = (w, h)
            for widget in (*self._edges, *self._corners):
                widget.lift()

    def set_colors(self, *, bg: str | None = None, border: str | None = None, outer_bg: str | None = None):
        changed = False
        if bg is not None and bg != self._fill:
            self._fill = bg
            super().configure(bg=bg)
            changed = True
        if border is not None and border != self._border:
            self._border = border
            changed = True
        if outer_bg is not None and outer_bg != self._outer_bg:
            self._outer_bg = outer_bg
            changed = True
        if changed:
            self._apply_corner_art()

    def configure(self, cnf=None, **kw):
        if not kw and (cnf is None or isinstance(cnf, str)):
            return super().configure(cnf)
        if cnf:
            kw = {**cnf, **kw}
        border = kw.pop('highlightbackground', None)
        bg = kw.get('bg', kw.get('background'))
        outer = kw.pop('outer_bg', None)
        res = super().configure(**kw) if kw else None
        if border is not None or bg is not None or outer is not None:
            self.set_colors(bg=bg, border=border, outer_bg=outer)
        return res

    config = configure


class PillBadge(tk.Canvas):
    """Anti-aliased rounded pill badge with optional pulsing status dot."""

    def __init__(self, parent, text: str = '', *, fill: str = PANEL2, border: str = BORDER,
                 fg: str = FG, dot_color: str | None = None, pulse: bool = False,
                 font_size: int = 9, bold: bool = True, padx: int = 12, pady: int = 5,
                 outer_bg: str | None = None, cursor: str = ''):
        self._outer = outer_bg if outer_bg is not None else parent.cget('bg')
        super().__init__(parent, bg=self._outer, highlightthickness=0, bd=0,
                         takefocus=0, cursor=cursor)
        self._fill = fill
        self._border = border
        self._fg = fg
        self._dot_color = dot_color
        self._text = text
        self._font = tkfont.Font(self, family=FONT, size=font_size, weight='bold' if bold else 'normal')
        self._padx = padx
        self._pady = pady
        self._pulse_loop = PulseLoop(self, period=1.8)
        self._pulse_enabled = pulse
        self._photo = None
        self._bg_item = self.create_image(0, 0, anchor='nw')
        self._dot_item = self.create_oval(0, 0, 0, 0, outline='', state='hidden')
        self._text_item = self.create_text(0, 0, anchor='w', fill=self._fg, font=self._font)
        self.bind('<Destroy>', lambda _e: self._pulse_loop.stop(), add='+')
        self._redraw()

    def set_badge(self, text: str | None = None, *, fill: str | None = None, border: str | None = None,
                  fg: str | None = None, dot_color: str | None = ..., pulse: bool | None = None):
        before = self._text, self._fill, self._border, self._fg, self._dot_color, self._pulse_enabled
        if text is not None:
            self._text = text
        if fill is not None:
            self._fill = fill
        if border is not None:
            self._border = border
        if fg is not None:
            self._fg = fg
        if dot_color is not ...:
            self._dot_color = dot_color
        if pulse is not None:
            self._pulse_enabled = pulse
        if before != (self._text, self._fill, self._border, self._fg, self._dot_color, self._pulse_enabled):
            self._redraw()

    def _redraw(self):
        text_w = self._font.measure(self._text) if self._text else 0
        line_h = self._font.metrics('linespace')
        dot_gap = 14 if self._dot_color else 0
        w = max(28, text_w + dot_gap + self._padx * 2)
        h = max(24, line_h + self._pady * 2)
        radius = h // 2
        self.configure(width=w, height=h)
        self._photo = rounded_rect_photo(self, w, h, radius, self._fill, self._border, self._outer)
        self.itemconfigure(self._bg_item, image=self._photo)
        x_cursor = self._padx
        if self._dot_color:
            cy = h / 2
            self.coords(self._dot_item, x_cursor, cy - 3.5, x_cursor + 7, cy + 3.5)
            self.itemconfigure(self._dot_item, fill=self._dot_color, state='normal')
            x_cursor += dot_gap
        else:
            self.itemconfigure(self._dot_item, state='hidden')
        self.coords(self._text_item, x_cursor, h / 2)
        self.itemconfigure(self._text_item, text=self._text, fill=self._fg)
        self._pulse_loop.stop()
        if self._pulse_enabled and self._dot_color:
            base = self._dot_color

            def on_pulse(wave: float):
                if self.winfo_exists():
                    self.itemconfigure(self._dot_item, fill=lerp_color(self._fill, base, 0.45 + 0.55 * wave))

            self._pulse_loop.start(on_pulse)


class PipelineBar(RoundedFrame):
    def __init__(self, parent, actions, *, outer_bg: str = BG):
        super().__init__(parent, bg=PANEL, border=BORDER, outer_bg=outer_bg, radius=12)
        self._active_watch = False
        self._pulse = PulseLoop(self, period=2.2)
        nodes = tk.Frame(self, bg=PANEL)
        nodes.pack(padx=12, pady=12)
        self.buttons = {}
        self._arrows = []
        for label, kind, action in actions:
            if self.buttons:
                arrow = tk.Label(nodes, text='→', bg=PANEL, fg=MUTED, font=(FONT, 11))
                arrow.pack(side='left', padx=4)
                self._arrows.append(arrow)
            button = rounded_button(nodes, label, action, kind, size=9, compact=True)
            button.configure(width=max(11, len(label)))
            if action is None:
                button.configure(state='disabled', cursor='', takefocus=False)
            else:
                button.bind('<Return>', lambda event: event.widget.invoke())
            button.pack(side='left')
            self.buttons[label] = button
        self.bind('<Destroy>', lambda _e: self._pulse.stop(), add='+')

    def set_live(self, live: bool):
        if self._active_watch == live:
            return
        self._active_watch = live
        if live:
            def tick(wave: float):
                for arrow, color in zip(self._arrows, (PINE_TEXT, ACCENT_HOVER, GREEN)):
                    arrow.configure(fg=lerp_color(MUTED, color, 0.35 + 0.65 * wave))
            self._pulse.start(tick)
        else:
            self._pulse.stop()
            for arrow in self._arrows:
                arrow.configure(fg=MUTED)


class TimelinePreview(tk.Canvas):
    """Visual split timeline card inspired by JetVideo web showcase."""

    def __init__(self, parent, *, outer_bg: str = PANEL):
        super().__init__(parent, bg=outer_bg, height=96, highlightthickness=0, bd=0, takefocus=0)
        self._outer = outer_bg
        self._photos: list[ImageTk.PhotoImage] = []
        self._parts: list[tuple[str, str, bool]] = []
        self._header_text = ''
        self._fast = False
        self._title_font = tkfont.Font(self, family=FONT, size=9, weight='bold')
        self._sub_font = tkfont.Font(self, family=MONO, size=8)
        self._pill_font = tkfont.Font(self, family=FONT, size=8, weight='bold')
        self.bind('<Configure>', lambda _e: self._draw())

    def update_timeline(self, parts: list[tuple[str, str, bool]], *, header: str = '', fast: bool = False):
        parts = parts[:3]
        if parts == self._parts and header == self._header_text and fast == self._fast:
            return
        self._parts = parts
        self._header_text = header
        self._fast = fast
        self._draw()

    def _draw(self):
        w = max(260, self.winfo_width())
        h = 94
        self.configure(height=h)
        self.delete('all')
        self._photos.clear()
        bg_photo = rounded_rect_photo(self, w, h, 10, INPUT_BG, BORDER, self._outer)
        self._photos.append(bg_photo)
        self.create_image(0, 0, anchor='nw', image=bg_photo)

        if self._header_text:
            self.create_text(12, 13, anchor='w', text=self._header_text, fill=MUTED, font=self._pill_font)
        if self._fast:
            badge = tr('По ключевым кадрам')
            pill_w = self._pill_font.measure(badge) + 18
            pill = rounded_rect_photo(self, pill_w, 18, 9, PINE_TINT, PINE_BORDER, INPUT_BG)
            self._photos.append(pill)
            self.create_image(w - pill_w - 10, 4, anchor='nw', image=pill)
            self.create_text(w - pill_w // 2 - 10, 13, text=badge, fill=PINE_TEXT, font=self._pill_font)

        if not self._parts:
            return
        count = len(self._parts)
        gap = 8
        avail = max(120, w - 24 - gap * (count - 1))
        weights = [0.68 if is_tail else 1.0 for _, _, is_tail in self._parts]
        total_wt = sum(weights) or 1.0
        x = 12
        top_y = 26
        box_h = 56
        for idx, ((name, span, is_tail), wt) in enumerate(zip(self._parts, weights)):
            cw = max(56, round(avail * (wt / total_wt)))
            if idx == count - 1:
                cw = max(56, w - 12 - x)
            fill = ACCENT_TINT if is_tail else PINE_TINT
            border = ACCENT_BORDER if is_tail else PINE_BORDER
            sub_color = ACCENT_HOVER if is_tail else PINE_TEXT
            photo = rounded_rect_photo(self, cw, box_h, 9, fill, border, INPUT_BG)
            self._photos.append(photo)
            self.create_image(x, top_y, anchor='nw', image=photo)
            trimmed = name if self._title_font.measure(name) <= cw - 16 else name[:max(4, (cw - 24) // 7)] + '…'
            self.create_text(x + 10, top_y + 18, anchor='w', text=trimmed, fill=FG, font=self._title_font)
            self.create_text(x + 10, top_y + 39, anchor='w', text=span, fill=sub_color, font=self._sub_font)
            x += cw + gap


def style_ttk(root: tk.Misc):
    """Applies unified Midnight Obsidian + Violet + Pine ttk styles across the app."""
    style = ttk.Style(root)
    try:
        style.theme_use('clam')
    except tk.TclError:
        pass

    # Treeviews
    for prefix, row_h in (('Modern', 35), ('History.Modern', 30), ('Ad', 32)):
        name = f'{prefix}.Treeview'
        style.configure(
            name,
            font=(FONT, 10),
            rowheight=row_h,
            background=PANEL,
            foreground=FG,
            fieldbackground=PANEL,
            borderwidth=0,
            relief='flat',
        )
        style.map(
            name,
            background=[('selected', ACCENT_TINT)],
            foreground=[('selected', '#FFFFFF')],
        )
    style.configure(
        'Ad.Treeview',
        background=INPUT_BG,
        fieldbackground=INPUT_BG,
    )
    for heading in ('Modern.Treeview.Heading', 'Ad.Treeview.Heading'):
        style.configure(
            heading,
            font=(FONT, 9, 'bold'),
            foreground=MUTED,
            background=PANEL2,
            padding=(12, 10),
            borderwidth=0,
            relief='flat',
        )
        style.map(heading, background=[('active', PANEL3)], foreground=[('active', FG)])

    # Comboboxes
    for combo in ('Profile.TCombobox', 'Ad.TCombobox', 'TCombobox'):
        style.configure(
            combo,
            font=(FONT, 10),
            fieldbackground=INPUT_BG,
            background=PANEL2,
            foreground=FG,
            arrowcolor=ACCENT_HOVER,
            bordercolor=BORDER,
            lightcolor=INPUT_BG,
            darkcolor=INPUT_BG,
            padding=(8, 6),
        )
        style.map(
            combo,
            fieldbackground=[('readonly', INPUT_BG), ('active', PANEL2)],
            foreground=[('readonly', FG)],
            background=[('readonly', PANEL2), ('active', PANEL3)],
            bordercolor=[('focus', ACCENT), ('active', ACCENT_BORDER)],
        )

    for widget_style in ('Ad.TSpinbox', 'Ad.TEntry', 'TEntry'):
        style.configure(
            widget_style,
            fieldbackground=INPUT_BG,
            background=PANEL2,
            foreground=FG,
            insertcolor=FG,
            bordercolor=BORDER,
            lightcolor=INPUT_BG,
            darkcolor=INPUT_BG,
            arrowcolor=MUTED,
            padding=5,
        )
        style.map(widget_style, bordercolor=[('focus', ACCENT)])

    style.configure(
        'Timezone.TMenubutton',
        background=INPUT_BG,
        foreground=FG,
        arrowcolor=PINE_TEXT,
        bordercolor=BORDER,
        lightcolor=INPUT_BG,
        darkcolor=INPUT_BG,
        padding=(10, 7),
        font=(FONT, 10),
        anchor='w',
        width=26,
    )
    style.map('Timezone.TMenubutton', background=[('active', PANEL2)], bordercolor=[('active', PINE_BORDER)])

    style.configure(
        'Actions.TMenubutton',
        background=PANEL2,
        foreground=FG,
        arrowcolor=MUTED,
        bordercolor=BORDER,
        lightcolor=PANEL2,
        darkcolor=PANEL2,
        padding=(12, 8),
        font=(FONT, 10, 'bold'),
        focuscolor=ACCENT,
    )
    style.map('Actions.TMenubutton', background=[('active', PANEL3)], bordercolor=[('active', ACCENT_BORDER)])

    # Progressbars (Pine -> Bright Teal for completion vibe)
    style.configure(
        'Ad.Horizontal.TProgressbar',
        troughcolor=INPUT_BG,
        background=PINE,
        bordercolor=BORDER,
        lightcolor=PINE_TEXT,
        darkcolor=PINE,
        thickness=6,
    )

    # Notebook
    style.configure('Ad.TNotebook', background=PANEL, borderwidth=0, tabmargins=(0, 0, 0, 6))
    style.configure(
        'Ad.TNotebook.Tab',
        background=PANEL2,
        foreground=MUTED,
        borderwidth=0,
        padding=(12, 8),
        font=(FONT, 10, 'bold'),
    )
    style.map(
        'Ad.TNotebook.Tab',
        background=[('selected', ACCENT_TINT), ('active', PANEL3)],
        foreground=[('selected', '#DCD6FF'), ('active', FG)],
    )

    # Slim arrowless dark scrollbars
    for orient, sb_style in (
        ('Vertical', 'Vertical.TScrollbar'),
        ('Vertical', 'Ad.Vertical.TScrollbar'),
        ('Horizontal', 'Horizontal.TScrollbar'),
    ):
        sticky = 'ns' if orient == 'Vertical' else 'ew'
        style.layout(sb_style, [
            (f'{orient}.Scrollbar.trough', {'sticky': sticky, 'children': [
                (f'{orient}.Scrollbar.thumb', {'expand': True, 'sticky': sticky}),
            ]}),
        ])
        style.configure(
            sb_style,
            troughcolor=PANEL,
            background=BORDER,
            bordercolor=PANEL,
            lightcolor=BORDER,
            darkcolor=BORDER,
            gripcount=0,
            width=8,
        )
        style.map(sb_style, background=[('active', ACCENT_BORDER), ('pressed', ACCENT)])

    style.configure('TScale', background=PANEL, troughcolor=INPUT_BG, sliderrelief='flat')
    style.configure('TButton', background=PANEL2, foreground=FG, bordercolor=BORDER,
                    darkcolor=BORDER, lightcolor=BORDER, padding=(7, 4), focuscolor=ACCENT)
    style.map('TButton', background=[('active', PANEL3)], foreground=[('disabled', MUTED)])

    root.option_add('*TCombobox*Listbox.background', PANEL2)
    root.option_add('*TCombobox*Listbox.foreground', FG)
    root.option_add('*TCombobox*Listbox.selectBackground', ACCENT_TINT)
    root.option_add('*TCombobox*Listbox.selectForeground', FG)
