from pathlib import Path

import pytest

import portfolio
from process_lock import WorkspaceBusy, exclusive_workspace
from profiles import ProfileError, ProfileStore
from publisher_ui import initialize_workspace, read_json, write_json


@pytest.fixture
def accounts(tmp_path):
    workspace = tmp_path / 'workspace'
    initialize_workspace(workspace)
    store = ProfileStore(workspace)
    selected = store.selected()
    another = store.create('Second account')
    archived = store.create('Archived account')
    store.set_active(archived.id, False)
    config = read_json(another.root / 'config.json', {})
    config['scheduled_folder'] = str(tmp_path / 'custom-scheduled')
    store.save_folders(another.id, config)
    return store, selected, another, archived


def test_clear_selected_profile_then_all_including_archived(accounts):
    store, selected, another, archived = accounts
    profiles = [selected, another, archived]
    folders = portfolio.scheduled_folders(store, [profile.id for profile in profiles])
    assert folders[another.id] == store.workspace.parent / 'custom-scheduled'
    for profile in profiles:
        (folders[profile.id] / 'queued.mp4').write_bytes(b'dummy clip')
        (profile.root / 'ready' / 'ready.mp4').write_bytes(b'ready')
        (profile.root / 'posted' / 'posted.mp4').write_bytes(b'posted')
        write_json(profile.root / 'state.json', {'items': {'7': {'status': 'scheduled'}}})
    scheduled = folders[selected.id]
    (scheduled / 'example.txt').write_text('fixture', encoding='utf-8')
    (scheduled / 'nested').mkdir()
    (scheduled / 'nested' / 'keep.mp4').write_bytes(b'nested')

    assert portfolio.clear_scheduled_files(store.workspace, {selected.id: scheduled}) == (2, [])
    assert not (scheduled / 'queued.mp4').exists()
    assert (folders[another.id] / 'queued.mp4').exists()
    assert (folders[archived.id] / 'queued.mp4').exists()
    assert portfolio.clear_scheduled_files(store.workspace, folders) == (2, [])
    assert portfolio.clear_scheduled_files(store.workspace, folders) == (0, [])
    assert (scheduled / 'nested' / 'keep.mp4').exists()
    for profile in profiles:
        assert (profile.root / 'ready' / 'ready.mp4').exists()
        assert (profile.root / 'posted' / 'posted.mp4').exists()
        assert read_json(profile.root / 'state.json', {}) == {'items': {'7': {'status': 'scheduled'}}}


def test_cleanup_rejects_folder_changed_after_confirmation(accounts):
    store, selected, _, _ = accounts
    folders = portfolio.scheduled_folders(store, [selected.id])
    confirmed_clip = folders[selected.id] / 'old.mp4'
    confirmed_clip.write_bytes(b'keep')
    new_folder = store.workspace.parent / 'new-scheduled'
    config = read_json(selected.root / 'config.json', {})
    config['scheduled_folder'] = str(new_folder)
    store.save_folders(selected.id, config)
    new_clip = new_folder / 'new.mp4'
    new_clip.write_bytes(b'keep')
    with pytest.raises(portfolio.PortfolioError):
        portfolio.clear_scheduled_files(store.workspace, folders)
    assert confirmed_clip.exists() and new_clip.exists()


def test_cleanup_rejects_shared_folder_from_old_settings(accounts):
    store, selected, another, _ = accounts
    ready = selected.root / 'ready'
    clip = ready / 'keep.mp4'
    clip.write_bytes(b'keep')
    config = read_json(another.root / 'config.json', {})
    config['scheduled_folder'] = str(ready)
    write_json(another.root / 'config.json', config)
    with pytest.raises(ProfileError):
        portfolio.scheduled_folders(store, [another.id])
    assert clip.exists()


def test_workspace_lock_and_file_errors_leave_other_files_consistent(accounts, monkeypatch):
    store, selected, _, _ = accounts
    folders = portfolio.scheduled_folders(store, [selected.id])
    scheduled = folders[selected.id]
    busy = scheduled / 'busy.mp4'
    available = scheduled / 'available.mp4'
    for file in (busy, available):
        file.write_bytes(b'fixture')
    with exclusive_workspace(store.workspace), pytest.raises(WorkspaceBusy):
        portfolio.clear_scheduled_files(store.workspace, folders)
    assert busy.exists() and available.exists()

    unlink = Path.unlink

    def deny_one(path):
        if path == busy:
            raise PermissionError('fixture: in use')
        return unlink(path)

    with monkeypatch.context() as patched:
        patched.setattr(Path, 'unlink', deny_one)
        removed, errors = portfolio.clear_scheduled_files(store.workspace, folders)
    assert removed == 1
    assert len(errors) == 1 and busy.name in errors[0]
    assert busy.exists() and not available.exists()
