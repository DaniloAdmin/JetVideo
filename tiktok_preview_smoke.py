from datetime import datetime, timedelta
from pathlib import Path
import json
from tempfile import TemporaryDirectory
import time
from unittest.mock import patch

from app_info import VERSION, application_folder
from publisher_ui import ModernApp, initialize_workspace
from studio import Studio
from tiktok_buffer import BufferAccount, BufferPublishResult
from tiktok_preview_ui import local_schedule


def wait_for(app, condition, timeout=12):
    limit = time.monotonic() + timeout
    while time.monotonic() < limit:
        app.update()
        if condition():
            return
        time.sleep(0.02)
    raise AssertionError('Timed out waiting for TikTok preview')


def run(report: Path):
    app = Studio(locale_code='ru')
    workspace_folder = TemporaryDirectory(dir=report.parent, prefix='publisher-')
    try:
        app.update()
        with patch('requests.sessions.Session.request', side_effect=AssertionError('Network in demo')):
            workspace = Path(workspace_folder.name)
            initialize_workspace(workspace)
            with patch.object(ModernApp, '_choose_startup_workspace', return_value=(workspace, workspace / 'preferences.json')):
                app.show('publisher')
            app.publisher.tiktok_button.invoke()
            app.publisher.switch('history')
            assert not app.publisher.tiktok_button.winfo_manager()
            app.publisher.switch('dashboard')
            assert app.publisher.tiktok_button.winfo_manager() == 'pack'
            preview = app.tiktok_preview
            wait_for(app, lambda: not preview.busy and preview.info is not None)
            assert preview.path == application_folder() / 'Пример' / 'tiktok-preview.mp4'
            assert preview.info.has_audio and preview.frame is not None
            assert preview.privacy_box.current() == -1
            assert preview.session is None
            preview.caption.insert('1.0', 'Тестовый ролик #jetvideo')
            preview.send_button.invoke()
            assert 'видимость' in preview.status.get()
            preview.play_button.invoke()
            wait_for(app, lambda: preview.position > 0.3)
            preview.play_button.invoke()
            assert preview.playback is None
            preview.slider.set(3.25)
            preview._seek()
            wait_for(app, lambda: not preview.busy)
            preview.cover_button.invoke()
            assert preview.cover_ms == 3250
            preview.edit_button.invoke()
            assert str(preview.path) in app.editor.video_files
            assert preview.window.state() == 'withdrawn'
            app.show('publisher')
            app.publisher.tiktok_button.invoke()
            assert preview.caption.get('1.0', 'end-1c') == 'Тестовый ролик #jetvideo'
            preview.privacy_box.current(len(preview.privacy_options) - 1)
            with patch('tiktok_preview_ui.messagebox.askyesno', return_value=False) as confirm:
                preview.send_button.invoke()
                confirm.assert_called_once()
                assert not preview.busy
            with patch('tiktok_preview_ui.messagebox.askyesno', return_value=True) as confirm:
                preview.send_button.invoke()
                confirm.assert_called_once()
                wait_for(app, lambda: not preview.busy)
            assert 'смоделированы' in preview.status.get()
            assert preview.publish_id is None

            credentials = application_folder() / 'JetVideo.portable'
            first = BufferAccount('org-a', 'Team A', 'channel-a', 'example_one', 'Example', 'service-a')
            second = BufferAccount('org-b', 'Team B', 'channel-b', 'example_two', 'Example', 'service-b')
            scheduled = BufferPublishResult('mock-post', 'scheduled', '2026-12-02T10:30:00Z')
            with patch.object(preview, '_find_credentials', return_value=credentials), \
                 patch('tiktok_preview_ui.list_buffer_accounts', return_value=(first, second)) as load_accounts, \
                 patch('tiktok_preview_ui.publish_buffer_video', return_value=scheduled) as publish, \
                 patch('tiktok_preview_ui.fetch_buffer_status', return_value=BufferPublishResult('mock-post', 'sent', None)) as status:
                preview.refresh_buffer()
                wait_for(app, lambda: not preview.buffer_refreshing)
                load_accounts.assert_called_once_with(credentials)
                assert preview.target is None
                assert preview.send_button['state'] == 'disabled'
                preview.target_box.current(1)
                preview.target_box.event_generate('<<ComboboxSelected>>')
                assert preview.target.account == second
                assert not preview.direct_fields.winfo_manager()
                assert preview.schedule_fields.winfo_manager()
                preview.privacy_box.current(0)
                preview.privacy_box.event_generate('<<ComboboxSelected>>')
                preview.schedule_custom.set(True)
                preview._toggle_schedule()
                preview.schedule_date.set('invalid')
                with patch('tiktok_preview_ui.messagebox.askyesno') as confirm:
                    preview.send_button.invoke()
                    confirm.assert_not_called()
                    assert 'ДД.ММ.ГГГГ' in preview.status.get()
                preview.schedule_date.set((datetime.now() + timedelta(days=1)).strftime('%d.%m.%Y'))
                preview.schedule_time.set('19:45')
                due = local_schedule(preview.schedule_date.get(), '19:45')
                with patch('tiktok_preview_ui.messagebox.askyesno', return_value=False) as confirm:
                    preview.send_button.invoke()
                    assert '@example_two' in confirm.call_args.args[1]
                    publish.assert_not_called()
                with patch('tiktok_preview_ui.messagebox.askyesno', return_value=True):
                    preview.send_button.invoke()
                    wait_for(app, lambda: not preview.busy)
                assert publish.call_args.args == (credentials, second, preview.path)
                assert publish.call_args.kwargs['confirmed'] is True
                assert publish.call_args.kwargs['due_at'] == due
                assert publish.call_args.kwargs['scheduling_type'] == 'automatic'
                assert 'запланировал' in preview.status.get()
                preview.status_button.invoke()
                wait_for(app, lambda: not preview.busy)
                status.assert_called_once_with(credentials, second, 'mock-post')
                assert 'подтвердил публикацию' in preview.status.get()
                preview.target_box.current(0)
                preview.target_box.event_generate('<<ComboboxSelected>>')
                preview.privacy_box.current(1)
                preview.privacy_box.event_generate('<<ComboboxSelected>>')
                assert preview.send_button['text'] == 'Запланировать напоминание'
                publish.return_value = BufferPublishResult('reminder', 'scheduled', due.isoformat(), 'notification')
                with patch('tiktok_preview_ui.messagebox.askyesno', return_value=True) as confirm:
                    preview.send_button.invoke()
                    assert 'Для друзей' in confirm.call_args.args[1]
                    wait_for(app, lambda: not preview.busy)
                assert publish.call_args.args == (credentials, first, preview.path)
                assert publish.call_args.kwargs['scheduling_type'] == 'notification'
                assert publish.call_args.kwargs['due_at'] == due
                assert 'запланировал напоминание' in preview.status.get()
                status.return_value = BufferPublishResult('reminder', 'sent', None, 'notification', 'notified')
                preview.status_button.invoke()
                wait_for(app, lambda: not preview.busy)
                assert 'отправил напоминание' in preview.status.get()
            preview.hide()
    finally:
        app.destroy()
        workspace_folder.cleanup()
    report.write_text(json.dumps({'version': VERSION, 'demo': 'passed', 'network': 'blocked',
                                  'preview_audio': True, 'seek_and_cover': True,
                                  'editor_roundtrip': True, 'explicit_consent': True,
                                  'buffer_selection': True, 'buffer_status': True,
                                  'dashboard_button': True, 'custom_schedule': True,
                                  'private_reminder': True}), encoding='utf-8')

