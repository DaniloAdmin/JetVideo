import app_info
import installed_data
from editor_ui import preference_path
from publisher_ui import data_home, find_workspace, read_json, write_json


def test_install_migrates_internal_workspace_and_editor_preferences(tmp_path, monkeypatch):
    install = tmp_path / 'Installed JetVideo'
    install.mkdir()
    (install / app_info.INSTALL_MARKER).touch()
    old_home = tmp_path / 'Local' / 'JetVideo Modern'
    old_editor = tmp_path / 'Roaming' / 'JetVideo Modern Editor' / 'preferences.json'
    monkeypatch.setattr(app_info, 'application_folder', lambda: install)
    monkeypatch.setattr(installed_data, 'application_folder', lambda: install)
    monkeypatch.setattr(installed_data, 'standard_data_home', lambda: old_home)
    monkeypatch.setattr(installed_data, 'standard_editor_preferences', lambda: old_editor)
    original = old_home / 'data'
    write_json(original / 'config.json', {'videos_folder': str(original / 'ready')})
    write_json(original / 'state.json', {'items': {'1': {'status': 'sent'}}})
    write_json(old_home / 'preferences.json', {'workspace': str(original)})
    write_json(old_home / 'ui-language.json', {'language': 'uk'})
    write_json(old_editor, {'cut_duration': '120'})
    write_json(old_editor.parent / 'subtitle-recovery' / 'draft.json', {'draft': True})
    (original / '.env').write_text('QA_TEST_CREDENTIAL=fake', encoding='utf-8')

    installed_data.migrate_installed_data()
    home = data_home()
    assert home == install / 'JetVideo Data'
    assert find_workspace(home)[0] == home / 'data'
    assert read_json(home / 'data' / 'config.json', {})['videos_folder'] == str(home / 'data' / 'ready')
    assert read_json(home / 'data' / 'state.json', {}) == {'items': {'1': {'status': 'sent'}}}
    assert (home / 'data' / '.env').read_bytes() == (original / '.env').read_bytes()
    assert read_json(preference_path(), {}) == {'cut_duration': '120'}
    assert read_json(home / 'subtitle-recovery' / 'draft.json', {}) == {'draft': True}
    assert read_json(home / 'ui-language.json', {}) == {'language': 'uk'}

    write_json(preference_path(), {'cut_duration': '90'})
    installed_data.migrate_installed_data()
    assert read_json(preference_path(), {}) == {'cut_duration': '90'}
    assert read_json(old_editor, {}) == {'cut_duration': '120'}


def test_install_keeps_chosen_external_workspace(tmp_path, monkeypatch):
    install = tmp_path / 'JetVideo'
    install.mkdir()
    (install / app_info.INSTALL_MARKER).touch()
    old_home = tmp_path / 'AppData'
    workspace = tmp_path / 'My videos'
    workspace.mkdir()
    write_json(old_home / 'preferences.json', {'workspace': str(workspace)})
    monkeypatch.setattr(app_info, 'application_folder', lambda: install)
    monkeypatch.setattr(installed_data, 'application_folder', lambda: install)
    monkeypatch.setattr(installed_data, 'standard_data_home', lambda: old_home)
    monkeypatch.setattr(installed_data, 'standard_editor_preferences', lambda: old_home / 'editor.json')

    installed_data.migrate_installed_data()

    assert find_workspace(data_home())[0] == workspace
    assert not (data_home() / 'data').exists()
