from pathlib import Path
import shutil
from tempfile import TemporaryDirectory

from app_info import INSTALL_MARKER, application_folder, portable_home
from editor_ui import standard_editor_preferences
from process_lock import exclusive_workspace
from publisher_ui import copy_workspace, find_workspace, read_json, standard_data_home, write_json


def migrate_installed_data() -> None:
    if not (application_folder() / INSTALL_MARKER).is_file():
        return
    home = portable_home()
    if home is None or home.exists():
        return

    old_home = standard_data_home()
    old_editor = standard_editor_preferences()
    previous = {
        'preferences.json': old_home / 'preferences.json',
        'ui-language.json': old_home / 'ui-language.json',
        'tiktok-preview.json': old_home / 'tiktok-preview.json',
        'editor-preferences.json': old_editor,
        'split-recovery.json': old_editor.with_name('split-recovery.json'),
        'subtitle-recovery/draft.json': old_editor.parent / 'subtitle-recovery' / 'draft.json',
        'subtitle-recovery/recognition.json': old_editor.parent / 'subtitle-recovery' / 'recognition.json',
    }
    workspace, _, status = find_workspace(old_home)
    if status == 'new' and (old_home / 'data' / 'config.json').is_file():
        workspace = old_home / 'data'
    sources = {name: path for name, path in previous.items() if path.is_file()}
    migrate_workspace = (
        workspace is not None and workspace.resolve().is_relative_to(old_home.resolve())
        and (workspace / 'config.json').is_file() and (workspace / 'state.json').is_file()
    )
    if not sources and not migrate_workspace:
        return

    with TemporaryDirectory(prefix='.jetvideo-migrate-', dir=home.parent) as temp:
        staged = Path(temp) / home.name
        staged.mkdir()
        for name, path in sources.items():
            target = staged / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, target)
        if migrate_workspace:
            destination = home / 'data'
            with exclusive_workspace(workspace):
                copy_workspace(workspace, staged / 'data', final_root=destination)
            preferences = read_json(staged / 'preferences.json', {})
            if not isinstance(preferences, dict):
                preferences = {}
            preferences['workspace'] = str(destination)
            write_json(staged / 'preferences.json', preferences)
        try:
            staged.rename(home)
        except FileExistsError:
            # Another instance finished the migration while this one was copying.
            if not home.is_dir():
                raise
