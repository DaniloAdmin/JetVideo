from __future__ import annotations

import gc
import queue
import sys
import threading
import tkinter as tk
import webbrowser
from pathlib import Path
from tkinter import messagebox, filedialog
from tkinter.font import Font

import bot
import background
import publisher_ui
from i18n import LANGUAGES, language, set_language, system_language, tr
from publisher_colors import (
    ACCENT, ACCENT_BORDER, ACCENT_HOVER, ACCENT_TINT, BG, BORDER, FG, FONT,
    MUTED, ON_ACCENT, PANEL, PANEL2, PANEL3, PINE_BORDER, PINE_TEXT,
    PINE_TINT, SIDEBAR,
)
from publisher_ui import ModernApp, WorkspaceSelectionRequired, bundled
from editor_ui import ModernVideoAdInserter
from guide_ui import GuideWindow, bind_tooltip
from handoff import build_plan, transfer
from app_info import APP_NAME, ISSUES_URL, PRODUCT_NAME, SITE_URL, application_folder
from installed_data import migrate_installed_data
from keyboard_shortcuts import install_windows_shortcuts
from local_qwen import qwen_files
from ui_icons import icon
from ui_motion import Tween
from ui_widgets import rounded_button, switch_button
from ui_widgets import PillBadge, RoundedFrame, bind_hover_fade, brand_logo, dark_window_caption, style_ttk


CONNECTION_HELP = {
    'BUFFER_API_KEY': ('BUFFER_SETUP', 'buffer-api'),
    'R2_ENDPOINT': ('R2_SETUP', 'r2-credentials'),
    'R2_ACCESS_KEY_ID': ('R2_SETUP', 'r2-credentials'),
    'R2_SECRET_ACCESS_KEY': ('R2_SETUP', 'r2-credentials'),
    'R2_BUCKET_NAME': ('R2_SETUP', 'r2-bucket'),
    'R2_PUBLIC_BASE_URL': ('R2_SETUP', 'r2-public-url'),
}
TAB_FILL = ACCENT_TINT
TAB_TEXT = '#DCD6FF'
TAB_HOVER = PANEL3


class Studio(tk.Tk):
    def __init__(self, *, locale_code=None, initial_page='editor', previous_outputs=()):
        self.language_file = publisher_ui.data_home() / 'ui-language.json'
        saved = publisher_ui.read_json(self.language_file, {})
        code = saved.get('language') if isinstance(saved, dict) else None
        set_language(locale_code or (code if isinstance(code, str) and code in LANGUAGES else system_language()))
        super().__init__()
        style_ttk(self)
        install_windows_shortcuts(self)
        self.title(APP_NAME)
        if self.tk.call('tk', 'windowingsystem') == 'win32':
            self.bind('<Map>', self._style_window_caption, add='+')
        self.geometry(f'{min(1280, self.winfo_screenwidth()-40)}x{min(820, self.winfo_screenheight()-90)}')
        self.minsize(960, 620)
        self.configure(bg=BG)
        self.publisher: ModernApp | None = None
        self.editor: ModernVideoAdInserter | None = None
        self.guide: GuideWindow | None = None
        self.tiktok_preview = None
        self._active = None
        self._motion = Tween(self)
        self._transfer_busy = False
        self._previous_outputs = previous_outputs
        self.reopen = None
        self._events = queue.Queue()
        self._tray = None
        self._quitting = False
        self.home = publisher_ui.data_home()
        self.after(100, self._drain_events)
        try:
            self.iconbitmap(str(bundled('icon.ico')))
        except (OSError, tk.TclError):
            pass
        self._create_shell()
        self.bind('<F1>', self.show_help)
        self.protocol('WM_DELETE_WINDOW', self._close)
        self.show(initial_page)

    def _style_window_caption(self, event):
        if event.widget is self:
            dark_window_caption(self)

    def _create_shell(self):
        wordmark_font = Font(self, family=FONT, size=16, weight='bold')
        top = tk.Frame(self, bg=SIDEBAR, height=max(66, wordmark_font.metrics('linespace') + 26))
        top.pack(side='top', fill='x')
        top.pack_propagate(False)
        ident = tk.Frame(top, bg=SIDEBAR)
        ident.pack(side='left', padx=(20, 22))
        self._logo_photo = brand_logo(ident, 36)
        tk.Label(ident, image=self._logo_photo, bg=SIDEBAR, bd=0).pack(side='left')
        brand_text = tk.Frame(ident, bg=SIDEBAR)
        brand_text.pack(side='left', padx=(10, 0))
        tk.Label(brand_text, text=PRODUCT_NAME, bg=SIDEBAR, fg=FG, font=(FONT, 15, 'bold')).pack(anchor='w')
        tk.Label(brand_text, text='Automatic Video Publisher', bg=SIDEBAR, fg=MUTED,
                 font=(FONT, 8)).pack(anchor='w')
        tk.Frame(top, bg=BORDER, width=1, height=28).pack(side='left', padx=(0, 16))
        self._build_header_actions(top)
        self.tabs = {}
        self._tab_shells = {}
        for key, title, symbol in (('editor', tr('Монтаж и нарезка'), 'edit'),
                                   ('publisher', tr('Публикации'), 'publish')):
            shell = RoundedFrame(top, bg=SIDEBAR, border=SIDEBAR, outer_bg=SIDEBAR, radius=10)
            shell.pack(side='left', padx=4)
            button = self._header_button(shell, title, symbol, lambda value=key: self.show(value),
                                         shell=shell, is_tab=True)
            button.pack(padx=2, pady=2)
            self.tabs[key] = button
            self._tab_shells[key] = shell
        tk.Frame(self, bg=BORDER, height=1).pack(side='top', fill='x')
        self.stage = tk.Frame(self, bg=BG)
        self.stage.pack(fill='both', expand=True)
        self.publisher_host = tk.Frame(self.stage, bg=BG)
        self.editor_host = tk.Frame(self.stage, bg=BG)

    def _header_button(self, parent, label, symbol, command, *, shell=None, is_tab=False):
        base_bg = SIDEBAR if is_tab else PANEL
        hover_bg = TAB_HOVER if is_tab else PANEL2
        button = tk.Button(parent, text=label, command=command, compound='left', bg=base_bg, fg=MUTED,
                           activebackground=hover_bg, activeforeground=FG, font=(FONT, 10, 'bold'),
                           borderwidth=0, relief='flat', highlightthickness=0,
                           padx=11, pady=7, cursor='hand2')
        button.icons = (icon(button, symbol, MUTED), icon(button, symbol, TAB_TEXT))
        button.configure(image=button.icons[0])
        if is_tab:
            bind_hover_fade(button, SIDEBAR, TAB_HOVER, base_fg=MUTED, hover_fg=FG,
                            border_widget=shell, base_border=SIDEBAR, hover_border=BORDER,
                            active_check=lambda: button['fg'] == TAB_TEXT)
        else:
            bind_hover_fade(button, PANEL, PANEL2, border_widget=shell,
                            base_border=BORDER, hover_border=ACCENT_BORDER)
        return button

    def _build_header_actions(self, top):
        actions = tk.Frame(top, bg=SIDEBAR)
        actions.pack(side='right', padx=(8, 18))
        self.watch_pill = PillBadge(actions, 'WATCH: OFF', fill=PANEL, border=BORDER,
                                    fg=MUTED, dot_color=MUTED, pulse=False,
                                    font_size=9, padx=12, pady=5, outer_bg=SIDEBAR, cursor='hand2')
        self.watch_pill.pack(side='left', padx=(0, 12))
        self.watch_pill.bind('<Button-1>', lambda _e: self.show('publisher'))
        bind_tooltip(self.watch_pill, tr('Статус фоновой публикации WATCH'))
        self.header_actions = {}
        for key, hint, command in (
            ('help', tr('Справка (F1)'), self.show_help),
            ('language', tr('Язык интерфейса'), self.show_languages),
            ('more', tr('Другие действия'), self.show_more),
        ):
            shell = RoundedFrame(actions, bg=PANEL, border=BORDER, outer_bg=SIDEBAR, radius=9)
            shell.pack(side='left', padx=3)
            button = self._header_button(shell, '', key, command, shell=shell, is_tab=False)
            button.configure(text=hint, compound='none', width=32, height=32, padx=0, pady=0)
            button.pack(padx=1, pady=1)
            bind_tooltip(button, hint)
            self.header_actions[key] = button
        self.language_menu = self._header_menu('language')
        self.more_menu = self._header_menu('more')
        self.more_menu.add_command(label=tr('Сайт JetVideo'), command=lambda: webbrowser.open(SITE_URL))
        self.more_menu.add_command(label=tr('Сообщить об ошибке'), command=lambda: webbrowser.open(ISSUES_URL))
        if qwen_files():
            self.more_menu.add_command(label=tr('Помощник JetVideo'), command=self.show_assistant)
        self.more_menu.add_command(label=tr('Запуск и восстановление'), command=self.show_background_settings)
        self.more_menu.add_command(label=tr('Выйти из JetVideo'), command=self._quit)
        self.selected_language = tk.StringVar(self, value=language())
        for code, name in LANGUAGES.items():
            self.language_menu.add_radiobutton(label=name, value=code, variable=self.selected_language,
                                               command=lambda selected=code: self.change_language(selected))

    def sync_watch_pill(self, watching: bool):
        if self._tray:
            self._tray.update(watching)
        if not hasattr(self, 'watch_pill') or not self.watch_pill.winfo_exists():
            return
        if watching:
            self.watch_pill.set_badge(f'WATCH: {watching}' if watching > 1 else 'WATCH: ON', fill=PINE_TINT, border=PINE_BORDER,
                                      fg=PINE_TEXT, dot_color=PINE_TEXT, pulse=True)
        else:
            self.watch_pill.set_badge('WATCH: OFF', fill=PANEL, border=BORDER,
                                      fg=MUTED, dot_color=MUTED, pulse=False)

    def _header_menu(self, key):
        return tk.Menu(self.header_actions[key], tearoff=False, bg=PANEL2, fg=FG,
                       activebackground=ACCENT, activeforeground=BG, font=(FONT, 11))

    def _set_tray(self, enabled):
        if enabled and not self._tray:
            from windows_tray import Tray
            self._tray = Tray(bundled('icon.ico'), self._events)
            self._tray.update(len(self.publisher.watching_ids()) if self.publisher else 0)
        if not enabled and self._tray:
            self._tray.close()
            self._tray = None

    def _tray_event(self, action):
        if action == 'menu' and self._tray:
            action = self._tray.menu()
        if not action or self._quitting:
            return
        self.deiconify()
        self.lift()
        if action == 'lost':
            self._set_tray(False)
        if self.grab_current():
            self.grab_current().winfo_toplevel().lift()
            return
        if action == 'exit':
            self._quit()
        elif action == 'logs':
            self.show('publisher')
            if self.publisher:
                self.publisher.switch('logs')

    def _unfinished(self):
        from editor_ui import preference_path
        from subtitle_draft import load_draft
        folder = preference_path().parent
        jobs = []
        if (folder / 'split-recovery.json').is_file():
            jobs.append(('split', tr('Продолжить нарезку')))
        draft = load_draft(folder / 'subtitle-recovery' / 'draft.json') or {}
        if draft.get('pending_recognition'):
            jobs.append(('recognition', tr('Продолжить распознавание')))
        if draft.get('pending_export'):
            jobs.append(('export', tr('Продолжить экспорт MP4')))
        return jobs

    def _resume_editor(self, kind):
        self.show('editor')
        if self.editor.busy:
            return
        if kind == 'split':
            self.editor.resume_split()
        else:
            self.editor.show_subtitles()
            subtitles = self.editor.subtitle_editor
            def resume():
                if not subtitles.top.winfo_exists() or not subtitles.top.winfo_viewable():
                    return
                if subtitles.job_cancel is not None:
                    subtitles.top.after(120, resume)
                elif kind == 'recognition':
                    subtitles.resume_recognition()
                else:
                    subtitles.resume_export()
            subtitles.top.after(120, resume)

    def start_background(self, startup=False):
        prefs = background.preferences(self.home)
        try:
            if sys.platform == 'win32' and prefs.get('tray'):
                self._set_tray(True)
            if prefs.get('resume') and (self.home / 'watch-session.json').is_file():
                from profiles import ProfileStore
                root, _, _ = publisher_ui.find_workspace(self.home)
                ids = background.WatchRecovery(self.home, ProfileStore(root)).restore() if root else []
                if ids:
                    self.show('publisher')
                    if self.publisher and self.publisher.workspace_dir.resolve() == root.resolve():
                        self.publisher.start_watch(restored=ids)
                else:
                    startup = False
                    messagebox.showwarning('WATCH', tr('Проверь папку, привязки аккаунтов и одобрение. WATCH не восстановлен.'), parent=self)
        except (OSError, ValueError, RuntimeError) as exc:
            startup = False
            messagebox.showwarning(APP_NAME, bot.redact(exc), parent=self)
        if startup and self._tray:
            self.withdraw()
        if self._unfinished() and not getattr(self, '_previous_outputs', ()):
            if self.state() == 'withdrawn':
                self._pending_jobs = True
            else:
                self.after(350, self.show_background_settings)

    def show_background_settings(self):
        if self.grab_current() or self._quitting:
            return
        popup = tk.Toplevel(self)
        popup.withdraw()
        popup.title(tr('Запуск и восстановление'))
        popup.configure(bg=BG)
        popup.transient(self)
        popup.resizable(False, False)
        body = tk.Frame(popup, bg=BG, padx=22, pady=18)
        body.pack(fill='both', expand=True)
        tk.Label(body, text=tr('Запуск и восстановление'), font=(FONT, 15, 'bold'),
                 bg=BG, fg=FG).pack(anchor='w', pady=(0, 10))
        prefs = background.preferences(self.home)
        variables = {}
        windows = sys.platform == 'win32'
        try:
            registered = windows and background.startup_enabled()
        except OSError:
            registered = False
        for key, checked, label, hint in (
                ('startup', registered, tr('Запускать при входе в Windows'),
                 tr('Только для текущего пользователя Windows.')),
                ('tray', bool(self._tray), tr('Сворачивать в трей при закрытии'),
                 tr('Крестик скроет окно. Для выхода используй меню значка или «…».')),
                ('resume', prefs.get('resume', False), tr('Возобновлять WATCH после сбоя'),
                 tr('После сбоя продолжат работу только включённые профили. Если одобрение отключено, WATCH сам отправит видео в Buffer.'))):
            block = tk.Frame(body, bg=PANEL, padx=12, pady=7)
            block.pack(fill='x', pady=3)
            var = variables[key] = tk.BooleanVar(popup, checked)
            switch = switch_button(block, label, var, size=10)
            switch.pack(anchor='w')
            if (not windows and key != 'resume') or (key == 'startup' and not getattr(sys, 'frozen', False)):
                switch.configure(state='disabled')
            tk.Label(block, text=hint, fg=MUTED, bg=PANEL, font=(FONT, 9), wraplength=440,
                     justify='left').pack(anchor='w', padx=6, pady=(1, 3))
        jobs = self._unfinished()
        if jobs:
            tk.Label(body, text=tr('Незавершённые задачи'), bg=BG, fg=PINE_TEXT,
                     font=(FONT, 10, 'bold')).pack(anchor='w', pady=(12, 4))
        def resume(kind):
            popup.destroy()
            self._resume_editor(kind)
        for kind, label in jobs:
            action = rounded_button(body, label, lambda k=kind: resume(k), 'pine_subtle', compact=True)
            action.pack(fill='x', pady=2)
            if self.editor and self.editor.busy:
                action.state(['disabled'])
        def save():
            startup, tray, resume_watch = (variables[k].get() for k in ('startup', 'tray', 'resume'))
            was_tray = self._tray is not None
            try:
                self._set_tray(tray)
                if startup != registered:
                    background.set_startup(startup)
                background.configure(self.home, tray, resume_watch)
                if self.publisher:
                    self.publisher.checkpoint_watch()
                if not resume_watch:
                    (self.home / 'watch-session.json').unlink(missing_ok=True)
            except (ValueError, OSError, RuntimeError) as error:
                try:
                    self._set_tray(was_tray)
                    if startup != registered and background.startup_enabled() == startup:
                        background.set_startup(registered)
                    background.configure(self.home, was_tray, prefs.get('resume', False))
                except (ValueError, OSError, RuntimeError):
                    pass
                messagebox.showerror(APP_NAME, bot.redact(error), parent=popup)
                return
            popup.destroy()
        buttons = tk.Frame(body, bg=BG)
        buttons.pack(fill='x', pady=(16, 0))
        rounded_button(buttons, tr('Сохранить'), save, 'primary').pack(side='right')
        rounded_button(buttons, tr('Закрыть'), popup.destroy).pack(side='right', padx=8)
        popup.bind('<Escape>', lambda e: popup.destroy())
        popup.update_idletasks()
        x = self.winfo_rootx() + max(0, (self.winfo_width() - popup.winfo_reqwidth()) // 2)
        y = self.winfo_rooty() + max(0, (self.winfo_height() - popup.winfo_reqheight()) // 2)
        popup.geometry(f'+{x}+{y}')
        popup.deiconify()
        popup.grab_set()

    def _show_menu(self, key, menu):
        anchor = self.header_actions[key]
        try:
            menu.tk_popup(anchor.winfo_rootx(), anchor.winfo_rooty() + anchor.winfo_height())
        finally:
            menu.grab_release()

    def show_more(self):
        self._show_menu('more', self.more_menu)

    def show_languages(self):
        self.selected_language.set(language())
        self._show_menu('language', self.language_menu)

    def change_language(self, code):
        self.selected_language.set(language())
        if code == language() or code not in LANGUAGES:
            return
        if self.tiktok_preview and self.tiktok_preview.busy:
            return
        if self._transfer_busy or (self.editor and self.editor.busy):
            messagebox.showinfo(tr('Язык'), tr('Дождись окончания текущей обработки и переключи язык снова.'), parent=self)
            return
        if self.publisher:
            if self.publisher._busy_accounts():
                return
            if self.publisher._unsaved_settings() and not messagebox.askyesno(
                tr('Несохранённые изменения'),
                tr('В настройках есть несохранённые изменения. Сменить язык без их сохранения?'), parent=self,
            ):
                return
        if self.editor and not self.editor.save_on_exit():
            return
        try:
            publisher_ui.write_json(self.language_file, {'language': code})
        except OSError as exc:
            messagebox.showerror(tr('Язык'), tr('Не удалось сохранить язык: {0}').format(exc), parent=self)
            return
        outputs = tuple(getattr(self.editor, 'rendered_files', self._previous_outputs))
        self.reopen = {'locale_code': code, 'initial_page': self._active, 'previous_outputs': outputs}
        self.destroy()

    def _new_guide(self, parent):
        filename = {'ru': 'README.ru.md', 'uk': 'README.uk.md', 'en': 'README.md'}[language()]
        return GuideWindow(parent, bundled(filename))

    def show_help(self, _event=None):
        if self.guide is not None and self.guide.winfo_exists():
            self.guide.deiconify()
            self.guide.lift()
            self.guide.focus_set()
        else:
            self.guide = self._new_guide(self)
        return 'break'

    def show_connection_help(self, key):
        document, section = CONNECTION_HELP[key]
        locale = language()
        suffix = '' if locale == 'en' else f'.{locale}'
        self.show_help()
        self.guide.open_section(bundled(f'docs/{document}{suffix}.md').resolve(), section)

    def show_assistant(self):
        self.show_help()
        self.guide.show_assistant()

    def show_captions_help(self):
        self.show_help()
        self.guide.open_section(self.guide.readme, 'captions-and-tags')

    def show_tiktok_preview(self):
        from tiktok_preview_ui import TikTokPreview

        if self.tiktok_preview is None:
            outputs = getattr(self.editor, 'rendered_files', ())
            recent = next((Path(path) for path in reversed(outputs) if Path(path).is_file()), None)
            sample = application_folder() / 'Пример' / 'tiktok-preview.mp4'
            self.tiktok_preview = TikTokPreview(self, self.open_tiktok_video_in_editor, recent or sample)
        self.tiktok_preview.show()

    def open_tiktok_video_in_editor(self, source: Path):
        self.show('editor')
        if self.editor.busy:
            return False
        name = str(source)
        if name not in self.editor.video_files:
            self.editor.video_files.append(name)
            if not self.editor.output_dir.get():
                self.editor.output_dir.set(str(source.parent / f'{PRODUCT_NAME} Output'))
            self.editor.refresh_video_list()
            self.editor._on_change()
        self.editor.video_list.selection_clear(0, 'end')
        index = self.editor.video_files.index(name)
        self.editor.video_list.selection_set(index)
        self.editor.video_list.see(index)
        return True

    def show_music_help(self, dialog):
        previous_focus = dialog.focus_get()
        guide = self._new_guide(dialog)
        guide.open_section(guide.readme, 'music-check')

        def restore_dialog(event):
            if event.widget is guide and dialog.winfo_viewable():
                dialog.grab_set()
                if previous_focus is not None and previous_focus.winfo_exists():
                    previous_focus.focus_set()

        guide.bind('<Destroy>', restore_dialog, add='+')
        guide.grab_set()

    def show(self, key: str):
        if self._active == key:
            return
        host = self.publisher_host if key == 'publisher' else self.editor_host
        if key == 'publisher' and self.publisher is None:
            for old in self.publisher_host.winfo_children():
                old.destroy()
            try:
                self.publisher = ModernApp(host, connection_help=self.show_connection_help,
                                           captions_help=self.show_captions_help, music_help=self.show_music_help,
                                           open_tiktok_preview=self.show_tiktok_preview,
                                           on_watch_change=self.sync_watch_pill)
                self.publisher.pack(fill='both', expand=True)
            except WorkspaceSelectionRequired:
                self._workspace_placeholder()
                self.show('editor')
                return
        elif key == 'editor' and self.editor is None:
            frame = tk.Frame(host, bg=BG)
            frame.pack(fill='both', expand=True)
            self.editor = ModernVideoAdInserter(frame)
            self.editor.on_send_to_publisher = self.handoff_rendered
            self.editor.on_select_from_ready = self.select_from_ready
            if self._previous_outputs:
                self.editor.rendered_files = list(self._previous_outputs)
                self.editor._update_badges()
        was_open = self._active is not None
        self._motion.cancel()
        other = self.editor_host if key == 'publisher' else self.publisher_host
        other.place_forget()
        host.place(x=0, rely=0, relwidth=1, relheight=1)
        self._active = key
        for tab, button in self.tabs.items():
            selected = tab == key
            if hasattr(button, '_hover_tween'):
                button._hover_tween.cancel()
                button._hover_tween.value = 1.0 if selected else 0.0
            button.configure(bg=TAB_FILL if selected else SIDEBAR, fg=TAB_TEXT if selected else MUTED,
                             image=button.icons[selected])
            if tab in self._tab_shells:
                self._tab_shells[tab].set_colors(
                    bg=TAB_FILL if selected else SIDEBAR,
                    border=ACCENT_BORDER if selected else SIDEBAR,
                )
        if was_open:
            offset = 12 if key == 'publisher' else -12
            self._motion.play(lambda progress: host.place_configure(x=round(offset * (1.0 - progress))))

    def _workspace_placeholder(self):
        for child in self.publisher_host.winfo_children():
            child.destroy()
        panel = RoundedFrame(self.publisher_host, bg=PANEL, border=ACCENT_BORDER, outer_bg=BG, radius=14)
        panel.pack(padx=70, pady=70, fill='x')
        tk.Label(panel, text=tr('Подключи рабочую папку JetVideo'), bg=PANEL, fg=FG,
                 font=(FONT, 17, 'bold')).pack(anchor='w', padx=26, pady=(26, 9))
        tk.Label(panel, text=tr('Монтаж доступен без настройки TikTok. Для публикации выбери существующий workspace или создай новый.'),
                 bg=PANEL, fg=MUTED, font=(FONT, 11), wraplength=750, justify='left').pack(anchor='w', padx=26, pady=(0, 18))
        btn_shell = RoundedFrame(panel, bg=ACCENT, border=ACCENT_HOVER, outer_bg=PANEL, radius=10)
        btn_shell.pack(anchor='w', padx=26, pady=(0, 24))
        btn = tk.Button(btn_shell, text=tr('Выбрать workspace'), command=lambda: self.show('publisher'),
                        bg=ACCENT, fg=ON_ACCENT, activebackground=ACCENT_HOVER, activeforeground=ON_ACCENT,
                        font=(FONT, 11, 'bold'), relief='flat', bd=0, highlightthickness=0,
                        padx=18, pady=9, cursor='hand2')
        btn.pack(padx=1, pady=1)
        bind_hover_fade(btn, ACCENT, ACCENT_HOVER, border_widget=btn_shell,
                        base_border=ACCENT_HOVER, hover_border=ACCENT_HOVER)

    def handoff_rendered(self, outputs: list[str]):
        if self._transfer_busy:
            return
        if not self.publisher:
            self.show('publisher')
            if not self.publisher:
                messagebox.showinfo(tr('Передача видео'), tr('Сначала подключи workspace JetVideo во вкладке «Публикации».'), parent=self)
                return
            self.show('editor')
        if self.publisher._busy_accounts():
            messagebox.showwarning(tr('JetVideo занят'), tr('Перед передачей дождись завершения операций с аккаунтами.'), parent=self)
            return
        targets = self.publisher._choose_video_targets()
        if not targets:
            return
        try:
            plan = build_plan(outputs, targets)
        except (OSError, ValueError, KeyError) as exc:
            messagebox.showerror(tr('Передача видео'), tr('Не удалось проверить ready и историю профилей:\n{0}').format(exc), parent=self)
            return
        detail = (tr('Готово к передаче: {0} файл(ов).\nСовпадающие файлы: {1}.\nПропущено (имя, история или файл): {2}.\nПереименовано для JetVideo: {3}.').format(len(plan.jobs), len(plan.existing), len(plan.skipped), len(plan.renamed)))
        if plan.renamed:
            detail += '\n\n' + '\n'.join(plan.renamed[:4])
        if plan.skipped:
            detail += '\n\n' + '\n'.join(plan.skipped[:6])
            if len(plan.skipped) > 6:
                detail += '\n…'
        if not plan.jobs and not plan.existing:
            messagebox.showinfo(tr('Передача видео'), detail, parent=self)
            return
        overwrite = False
        if plan.existing:
            choice = messagebox.askyesnocancel(
                tr('Совпадающие видео в ready'), detail + tr('\n\nЗаменить совпадающие файлы?\n«Нет» — пропустить их, «Отмена» — ничего не делать.'),
                parent=self, default='no')
            if choice is None:
                return
            overwrite = choice
        if not plan.jobs and not overwrite:
            messagebox.showinfo(tr('Готово'), tr('Новых видео для передачи нет. Совпадающие файлы оставлены без изменений.'), parent=self)
            return
        if not messagebox.askyesno(tr('Подтвердить передачу'),
                 tr('Скопировать {0} готовых видео в ready выбранных аккаунтов?\n\nЭто НЕ отправит их в Buffer и не изменит историю публикаций.').format(len(plan.jobs) + (len(plan.existing) if overwrite else 0)),
                 parent=self, default='yes'):
            return
        self._transfer_busy = True
        def work():
            try:
                done, errors = transfer(plan, overwrite=overwrite)
            except Exception as exc:
                done, errors = 0, [str(exc)]
            self._events.put(("handoff_done", (done, errors, plan)))
        threading.Thread(target=work, daemon=True, name='studio-ready-transfer').start()

    def _drain_events(self):
        try:
            while True:
                kind, payload = self._events.get_nowait()
                if kind == 'handoff_done':
                    self._handoff_done(*payload)
                elif kind == 'tray':
                    self._tray_event(payload)
                    if self._quitting:
                        return
                    if self.state() != 'withdrawn' and getattr(self, '_pending_jobs', False):
                        self._pending_jobs = False
                        self.after_idle(self.show_background_settings)
        except queue.Empty:
            pass
        self.after(100, self._drain_events)

    def select_from_ready(self):
        if not self.publisher:
            self.show('publisher')
            if not self.publisher:
                messagebox.showwarning(APP_NAME, tr('Подключи рабочую папку во вкладке «Публикации».'), parent=self)
                return
            self.show('editor')
        profile = self.publisher.store.selected()
        cfg = self.publisher.config_data
        folder = Path(cfg.get('videos_folder', 'ready'))
        folder = folder if folder.is_absolute() else profile.root / folder
        folder.mkdir(parents=True, exist_ok=True)
        paths = filedialog.askopenfilenames(
            parent=self, title=tr('Ролики из ready — {0}').format(profile.name), initialdir=str(folder),
            filetypes=[(tr('Видео'), '*.mp4 *.mov *.webm'), (tr('Все файлы'), '*.*')])
        if not paths:
            return
        added = 0
        for raw in paths:
            if raw not in self.editor.video_files:
                self.editor.video_files.append(raw)
                added += 1
        self.editor.refresh_video_list()
        self.editor._update_badges()
        self.editor._on_change()
        if added:
            self.editor.status.set(tr('Добавлено из ready: {0} видео. Аккаунт: {1}.').format(added, profile.name))

    def _handoff_done(self, done, errors, plan):
        self._transfer_busy = False
        if self.publisher:
            self.publisher._refresh_dashboard()
            self.publisher._refresh_accounts()
            self.publisher.append_log(tr('JetVideo: передано в ready {0} файл(ов). Ошибки: {1}.\n').format(done, len(errors)))
        report = tr('Скопировано в ready: {0}.\nОшибки копирования: {1}.\n\nДля публикации перейди во вкладку «Публикации» и нажми «Заполнить очередь».').format(done, len(errors))
        if errors:
            report += '\n\n' + '\n'.join(errors[:5])
        messagebox.showinfo(tr('Передача завершена'), report, parent=self)

    def _close(self):
        if self._tray and not self._quitting:
            if self.grab_current():
                self.grab_current().winfo_toplevel().lift()
                return
            self.withdraw()
            return
        self._quit()

    def _quit(self):
        if self._quitting:
            return
        if self.tiktok_preview and self.tiktok_preview.busy:
            messagebox.showinfo(APP_NAME, tr('Дождись завершения операции TikTok.'), parent=self)
            return
        if self._transfer_busy:
            messagebox.showwarning(tr('Передача видео'), tr('Копирование файлов ещё идёт. Дождись завершения, прежде чем закрывать приложение.'), parent=self)
            return
        if self.editor and not self.editor.save_on_exit():
            return
        if self.publisher and not self.publisher.confirm_close():
            return
        self._quitting = True
        if sys.platform == 'win32':
            self.attributes('-disabled', True)
        self._finish_exit()

    def _finish_exit(self):
        if self.publisher and self.publisher.watch_worker and self.publisher.watch_worker.is_alive():
            self.after(150, self._finish_exit)
            return
        self.destroy()

    def destroy(self):
        self._set_tray(False)
        if self.tiktok_preview:
            self.tiktok_preview.dispose()
        for callback in self.tk.splitlist(self.tk.call('after', 'info')):
            self.tk.call('after', 'cancel', callback)
        bot.set_log_callback(None)
        super().destroy()


def close_launch_splash():
    if getattr(sys, 'frozen', False):
        try:
            import pyi_splash
            pyi_splash.close()
        except (ImportError, OSError):
            pass


def main():
    if '--tiktok-preview-test' in sys.argv:
        close_launch_splash()
        import traceback
        from tiktok_preview_smoke import run

        report = Path(sys.argv[sys.argv.index('--tiktok-preview-test') + 1])
        try:
            run(report)
        except Exception:
            report.with_suffix('.error.txt').write_text(traceback.format_exc(), encoding='utf-8')
            raise SystemExit(1)
        return
    if '--portable-test' in sys.argv or '--smoke-test' in sys.argv:
        close_launch_splash()
        import traceback
        from smoke_test import check_portable_release, run

        portable = '--portable-test' in sys.argv
        option = '--portable-test' if portable else '--smoke-test'
        report = Path(sys.argv[sys.argv.index(option) + 1])
        try:
            if portable:
                check_portable_release(report)
            else:
                run(report, hold='--hold' in sys.argv)
        except Exception:
            report.parent.mkdir(parents=True, exist_ok=True)
            report.with_suffix('.error.txt').write_text(traceback.format_exc(), encoding='utf-8')
            raise SystemExit(1)
        return
    try:
        if sys.platform == 'win32':
            from windows_tray import show_existing
            if show_existing():
                close_launch_splash()
                return
        migrate_installed_data()
        options = {}
        startup = '--windows-startup' in sys.argv
        while options is not None:
            try:
                app = Studio(**options)
                app.start_background(startup)
                startup = False
                app.update_idletasks()
            finally:
                close_launch_splash()
            app.mainloop()
            options = app.reopen
            del app
            if options is not None:
                gc.collect()
    except (OSError, ValueError, RuntimeError) as exc:
        from bot import redact
        messagebox.showerror(tr('Не удалось открыть JetVideo'),
                             tr('Проверь рабочую папку и резервную копию настроек. Данные не сброшены.\n\n') + redact(exc))
        raise SystemExit(1)


if __name__ == '__main__':
    main()
