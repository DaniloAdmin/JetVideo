import tkinter as tk
from tkinter import ttk
from tkinter.font import Font

from publisher_colors import ACCENT, ACCENT_BORDER, ACCENT_TINT, BG, BORDER, FG, FONT, PANEL2, PINE_TEXT
from ui_widgets import RoundedFrame


class ChatTranscript(tk.Frame):
    def __init__(self, parent):
        super().__init__(parent, bg=BG)
        self.canvas = tk.Canvas(self, bg=BG, highlightthickness=0, bd=0, yscrollincrement=16)
        style = ttk.Style(self)
        style.layout('Chat.Vertical.TScrollbar', [
            ('Vertical.Scrollbar.trough', {'sticky': 'ns', 'children': [
                ('Vertical.Scrollbar.thumb', {'expand': True, 'sticky': 'nswe'}),
            ]}),
        ])
        style.configure('Chat.Vertical.TScrollbar', troughcolor=BG, background=BORDER,
                        bordercolor=BG, lightcolor=BORDER, darkcolor=BORDER, bordersize=0, width=8)
        gutter = tk.Frame(self, width=9, bg=BG)
        gutter.pack(side='right', fill='y')
        gutter.pack_propagate(False)
        self.scrollbar = ttk.Scrollbar(gutter, orient='vertical', command=self._scroll_view,
                                       style='Chat.Vertical.TScrollbar')
        self.canvas.configure(yscrollcommand=self._scrollbar_changed)
        self.canvas.pack(side='left', fill='both', expand=True)
        self.rows = tk.Frame(self.canvas, bg=BG)
        self.window = self.canvas.create_window(0, 0, window=self.rows, anchor='nw')
        self.font = Font(self, family=FONT, size=11)
        self.bubbles = []
        self._scroll_job = None
        self._follow = True
        self.canvas.bind('<Configure>', self._resize)
        self.rows.bind('<Configure>', lambda _event: self._update_region())
        for widget in (self.canvas, self.rows):
            self.bind_scroll(widget)

    def bind_scroll(self, widget):
        widget.bind('<MouseWheel>', self._wheel)
        widget.bind('<Button-4>', self._wheel)
        widget.bind('<Button-5>', self._wheel)

    def _wheel(self, event):
        direction = -1 if event.num == 4 or event.delta > 0 else 1
        self._scroll_view('scroll', direction * 3, 'units')
        return 'break'

    def _scroll_view(self, *args):
        self.canvas.yview(*args)
        self._follow = self.at_end()

    def _resize(self, event):
        self.canvas.itemconfigure(self.window, width=event.width)
        for bubble in self.bubbles:
            bubble.layout(event.width)
        self._update_region()

    def _scrollbar_changed(self, top, bottom):
        self.scrollbar.set(top, bottom)
        scrollable = float(bottom) - float(top) < .999
        if scrollable and not self.scrollbar.winfo_manager():
            self.scrollbar.pack(fill='both', expand=True)
        elif not scrollable and self.scrollbar.winfo_manager():
            self.scrollbar.pack_forget()

    def _update_region(self):
        self.canvas.configure(scrollregion=self.canvas.bbox('all') or (0, 0, 0, 0))
        if self._follow:
            self.canvas.yview_moveto(1)

    def at_end(self):
        return (1 - self.canvas.yview()[1]) * self.rows.winfo_height() <= 16

    def reveal(self, bubble=None):
        if self._scroll_job is not None:
            self.after_cancel(self._scroll_job)
        self._follow = bubble is None
        self._scroll_job = self.after_idle(self._wait_for_layout, bubble)

    def _wait_for_layout(self, bubble):
        self._scroll_job = self.after_idle(self._scroll_to, bubble)

    def _scroll_to(self, bubble):
        self._scroll_job = None
        self._update_region()
        if bubble is None:
            self.canvas.yview_moveto(1)
        elif bubble.winfo_exists():
            self.canvas.yview_moveto(bubble.winfo_y() / max(1, self.rows.winfo_height()))
            self._follow = self.at_end()

    def add(self, text, *, user=False, note=''):
        bubble = MessageBubble(self, text, user=user, note=note)
        bubble.pack(fill='x', padx=15, pady=(5, 4))
        self.bubbles.append(bubble)
        bubble.layout(self.canvas.winfo_width())
        return bubble

    def remove_first_turn(self):
        for bubble in self.bubbles[:2]:
            bubble.destroy()
        del self.bubbles[:2]

    def clear(self):
        if self._scroll_job is not None:
            self.after_cancel(self._scroll_job)
            self._scroll_job = None
        for bubble in self.bubbles:
            bubble.destroy()
        self.bubbles.clear()
        self._follow = True
        self.canvas.yview_moveto(0)

    def destroy(self):
        if self._scroll_job is not None:
            self.after_cancel(self._scroll_job)
        super().destroy()


class MessageBubble(tk.Frame):
    def __init__(self, transcript, text, *, user, note):
        super().__init__(transcript.rows, bg=BG)
        self.transcript = transcript
        self.user = user
        self.background = ACCENT_TINT if user else PANEL2
        self.surface = RoundedFrame(self, bg=self.background,
                                    border=ACCENT_BORDER if user else BORDER, radius=14)
        self.surface.pack(side='right' if user else 'left')
        self.note = tk.Label(self.surface, bg=self.background, fg=PINE_TEXT, font=(FONT, 9, 'bold'))
        self.set_note(note)
        self._body = tk.Frame(self.surface, bg=self.background, height=1, width=1)
        self._body.pack(padx=12, pady=(9 if not note else 5, 9))
        self._body.pack_propagate(False)
        self.text = tk.Text(self._body, bg=self.background, fg=FG, font=transcript.font, wrap='word',
                            bd=0, highlightthickness=0, padx=0, pady=0, cursor='xterm',
                            selectbackground=ACCENT, selectforeground=BG, state='disabled')
        self.text.pack(fill='both', expand=True)
        self.text.bind('<Configure>', lambda _event: self._size_text())
        self.actions = tk.Frame(self.surface, bg=self.background)
        self._measure_job = None
        self._width = 0
        self.value = ''
        for widget in (self, self.surface, self.note, self._body, self.text, self.actions):
            transcript.bind_scroll(widget)
        self.set_text(text)

    def set_note(self, value):
        self.note.configure(text=value)
        if value:
            self.note.pack(anchor='w', padx=12, pady=(9, 0), before=self._body if hasattr(self, '_body') else None)
        else:
            self.note.pack_forget()
        if hasattr(self, '_body'):
            self._body.pack_configure(pady=(4 if value else 9, 9))

    def set_text(self, value):
        self.text.configure(state='normal')
        self.text.delete('1.0', 'end')
        self.text.insert('1.0', value)
        self.text.configure(state='disabled')
        self.value = value
        self.layout(self.transcript.canvas.winfo_width())

    def append(self, value):
        self.text.configure(state='normal')
        self.text.insert('end', value)
        self.text.configure(state='disabled')
        self.value += value
        self.layout(self.transcript.canvas.winfo_width())

    def add_action(self, label, command):
        self.actions.pack(fill='x', padx=12, pady=(0, 7))
        button = tk.Button(self.actions, text=label, command=command, bd=0, relief='flat',
                           anchor='w', justify='left', bg=self.background, fg=PINE_TEXT,
                           activebackground=self.background, activeforeground=FG, font=(FONT, 9, 'bold'),
                           padx=0, pady=3, highlightthickness=1, highlightbackground=self.background,
                           highlightcolor=ACCENT, takefocus=True, cursor='hand2')
        button.configure(wraplength=max(1, self._width))
        button.pack(fill='x')
        self.transcript.bind_scroll(button)
        self.layout(self.transcript.canvas.winfo_width())
        return button

    def layout(self, viewport):
        if viewport < 60:
            viewport = 500
        limit = max(64, min(660, int((viewport - 30) * (.74 if self.user else .90)) - 24))
        measured = max((self.transcript.font.measure(line) for line in self.value.splitlines()), default=0)
        if self.note.cget('text'):
            measured = max(measured, self.transcript.font.measure(self.note.cget('text')))
        for button in self.actions.winfo_children():
            measured = max(measured, self.transcript.font.measure(button.cget('text')))
        width = min(limit, max(64, measured + 3))
        if width != self._width:
            self._width = width
            self._body.configure(width=width)
            self.note.configure(wraplength=width, justify='left')
            for button in self.actions.winfo_children():
                button.configure(wraplength=width)
        self._size_text()

    def _size_text(self):
        if self._measure_job is None:
            self._measure_job = self.after_idle(self._measure)

    def _measure(self):
        self._measure_job = None
        lines = int(self.text.tk.call(self.text._w, 'count', '-update', '-displaylines', '1.0', 'end') or 0)
        height = max(1, lines) * self.transcript.font.metrics('linespace') + 2
        if int(self._body.cget('height')) != height:
            self._body.configure(height=height)

    def destroy(self):
        if self._measure_job is not None:
            self.after_cancel(self._measure_job)
        super().destroy()
