from types import SimpleNamespace
import time
import tkinter as tk

from PIL import Image
import pytest

import editor_ui
import subtitle_ui
from subtitle_draft import load_draft
from subtitles import Cue


def test_subtitle_editor_restores_edits_and_can_resume_jobs(tmp_path, monkeypatch):
    source = tmp_path / 'видео.mp4'
    source.write_bytes(b'original video')
    output = tmp_path / 'итог.mp4'
    draft_path = tmp_path / 'subtitle-recovery' / 'draft.json'
    monkeypatch.setattr(editor_ui, 'preference_path', lambda: tmp_path / 'prefs.json')
    monkeypatch.setattr(subtitle_ui, 'resolve_video_tools', lambda *_: ('ffmpeg', 'ffprobe'))
    monkeypatch.setattr(subtitle_ui, 'probe_media', lambda *_: SimpleNamespace(duration=60, has_audio=True))
    monkeypatch.setattr(subtitle_ui, 'frame_at', lambda *_: Image.new('RGB', (160, 90)))

    def open_editor():
        try:
            root = tk.Tk()
        except tk.TclError:
            pytest.skip('Tk display unavailable')
        root.withdraw()
        editor = editor_ui.ModernVideoAdInserter(root)
        editor.video_files = [str(source)]
        editor.show_subtitles()
        captions = editor.subtitle_editor
        wait(root, lambda: not editor.busy)
        return root, captions

    original = [
        Cue(1000, 2000, 'Перша фраза', (1000, 1600), (20, 30)),
        Cue(3000, 4000, 'Вторая фраза'),
    ]
    pending_recognition = {'language': 'uk', 'quality': 'ggml-large-v3.bin', 'speech_only': True}
    pending_export = {'path': str(output), 'step': 120, 'use_nvenc': True}
    root, captions = open_editor()
    try:
        captions._load_cues(original, imported=True)
        captions._select_row(1)
        captions.text.delete('1.0', 'end')
        captions.text.insert('1.0', 'Несохранённая правка')
        captions.font.set('Montserrat')
        captions.selected_color = '#4ae9dd'
        captions.y.set('44')
        captions.time.set(3.42)
        captions.pending_recognition = pending_recognition
        captions.pending_export = pending_export
        wait(root, lambda: load_draft(draft_path)['text'] == 'Несохранённая правка')
    finally:
        root.destroy()

    root, captions = open_editor()
    try:
        assert captions.source == source
        assert captions.cues == original
        assert captions._selected() == 1
        assert captions.text.get('1.0', 'end-1c') == 'Несохранённая правка'
        assert captions.time.get() == pytest.approx(3.42)
        assert captions.font.get() == 'Montserrat'
        assert captions.selected_color == '#4ae9dd'
        assert captions.y.get() == '44'
        assert captions.import_hold_available
        assert captions.pending_recognition == pending_recognition
        assert captions.pending_export == pending_export
        assert captions.resume_recognition_button.winfo_manager() == 'pack'
        assert captions.resume_export_button.winfo_manager() == 'pack'

        calls = []
        monkeypatch.setattr(captions, 'auto_captions', lambda *, resume_device: calls.append(
            (captions.language.get(), captions.quality.get(), captions.speech_only.get(), resume_device)))
        captions.resume_recognition_button.invoke()
        assert calls == [('Українська', 'ggml-large-v3.bin', True, 'cpu')]

        def render(ffmpeg, input_path, destination, info, frame_size, cues, style, step, *args, **kwargs):
            calls.append((ffmpeg, input_path, destination, cues, step, kwargs))
            destination.write_bytes(b'exported')
            return destination

        monkeypatch.setattr(subtitle_ui, 'export_subtitled', render)
        captions.resume_export_button.invoke()
        wait(root, lambda: not captions.editor.busy)
        assert calls[-1] == ('ffmpeg', source, output, tuple(original), 120, {'use_nvenc': True, 'recover': True})
        assert captions.result == output
        assert not load_draft(draft_path)['pending_export']
    finally:
        root.destroy()


def wait(root, predicate):
    deadline = time.monotonic() + 5
    while True:
        root.update()
        if predicate():
            return
        assert time.monotonic() < deadline, 'timed out waiting for editor'
        time.sleep(.01)
