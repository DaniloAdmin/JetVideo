from types import SimpleNamespace
import tkinter as tk

import pytest

from ui_widgets import style_ttk
from watch_log_ui import WatchJournal


@pytest.fixture
def journal():
    try:
        root = tk.Tk()
    except tk.TclError as exc:
        pytest.skip(f'Tk display unavailable: {exc}')
    root.withdraw()
    style_ttk(root)
    board = WatchJournal(root)
    try:
        yield board
    finally:
        root.update_idletasks()
        root.destroy()


def feed_text(journal, profile_id):
    return journal._visible[profile_id].feed.view.get('1.0', 'end-1c')


def test_account_board_routes_events_and_pages_without_losing_history(journal):
    accounts = [(str(i), name, f'@channel{i}') for i, name in enumerate(('SBR', 'JOJO 1-6', 'OPM', 'Archive'))]
    journal.set_accounts(accounts)
    assert tuple(journal._visible) == ('0', '1', '2')

    queue = '[12:00:01] [SBR] Buffer queue: 5/10; свободно 5.\n'
    posted = '[12:00:02] [OPM] ✓ Часть 1 опубликована · Episode 1.mp4 · @channel2\n'
    other = '[12:00:03] [Archive] ✕ Ошибка WATCH: timeout\n'
    system = '[12:00:04] WATCH: слежу за 4 аккаунтами\n'
    for line in (queue, posted, other, system, queue):
        journal.append(line)

    assert journal._visible['0'].queue_count['text'] == '5/10'
    assert '×2' in feed_text(journal, '0')
    assert 'Episode 1.mp4' in feed_text(journal, '2')
    assert 'Episode 1.mp4' not in feed_text(journal, '0')
    assert journal.raw_text() == queue + posted + other + system + queue

    journal._next.invoke()
    assert tuple(journal._visible) == ('3',)
    assert 'timeout' in feed_text(journal, '3')
    journal._previous.invoke()
    assert '×2' in feed_text(journal, '0')

    journal.set_filter('publication')
    assert 'Buffer queue: 5/10' not in feed_text(journal, '0')
    assert 'Episode 1.mp4' in feed_text(journal, '2')
    journal._scope.set('system')
    journal._mount()
    journal.set_filter('all')
    assert 'слежу за 4 аккаунтами' in journal._system_feed.view.get('1.0', 'end-1c')

    journal._scope.set('accounts')
    journal._mount()
    journal._resize(SimpleNamespace(width=530))
    assert tuple(journal._visible) == ('0', '1')
    journal._resize(SimpleNamespace(width=330))
    assert tuple(journal._visible) == ('0',)


def test_account_board_shows_recent_publications_and_opens_correct_review(journal):
    journal.set_accounts([('a', 'SBR', '@sbr'), ('b', 'OPM', '@opm')])
    journal.set_activity([('a', 4, 12, ('Last posted.mp4',)), ('b', 0, 5, ())])
    assert journal._visible['a'].queue_count['text'] == '4/12'
    assert journal._visible['a'].recent_title['text'] == 'Last posted.mp4'
    assert journal._visible['b'].queue_count['text'] == '0/5'

    opened = []
    removed = []
    pending = [('b', 'item-id', 'Test preview.mp4', '18:00')]
    callback = lambda profile, item: opened.append((profile, item))
    journal.set_pending(pending, callback, lambda profile, item: removed.append((profile, item)))
    controls = journal._visible['b']._pending
    assert controls.winfo_manager() == 'pack'
    assert journal._visible['a']._pending.winfo_manager() == ''
    (row,) = controls._cards.winfo_children()
    button, remove = row.winfo_children()
    assert button['text'] == 'Test preview.mp4\n18:00'
    button.invoke()
    assert opened == [('b', 'item-id')]
    assert remove['text'] == 'Убрать'
    remove.invoke()
    assert removed == [('b', 'item-id')]

    journal.append('[12:00:01] [OPM] Buffer queue: 5/5; свободно 0.\n')
    assert journal._visible['b'].queue_count['text'] == '5/5'
    journal.clear()
    assert journal.raw_text() == ''
    assert 'Buffer queue' not in feed_text(journal, 'b')
    assert controls.winfo_manager() == 'pack'
    journal.set_pending((), callback)
    assert controls.winfo_manager() == ''
