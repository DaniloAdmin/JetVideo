import json

import pytest

import credential_store as store
from publisher_ui import parse_env, save_env
from tiktok_buffer import _credentials


pytestmark = pytest.mark.skipif(not store.WINDOWS_PROTECTION, reason='Windows DPAPI required')


def test_windows_saves_encrypted_keys_usable_by_buffer_preview(tmp_path):
    path = tmp_path / '.env'
    value = 'synthetic Buffer #key "тепер" \\ test'
    save_env(path, {'BUFFER_API_KEY': value, 'ACR_CHECK_WATCH': '1'})
    assert path.read_bytes().startswith(store.ENV_HEADER)
    assert value.encode() not in path.read_bytes()
    assert b'synthetic Buffer' not in path.read_bytes()
    assert _credentials(path) == (value, {'BUFFER_API_KEY': value, 'ACR_CHECK_WATCH': '1'})


def test_migration_preserves_credentials_and_legacy_settings(tmp_path):
    path = tmp_path / '.env'
    path.write_text('BUFFER_API_KEY="old#test"\nOTHER="setting"\n', encoding='utf-8-sig')
    store.protect_legacy_env(path)
    assert path.read_bytes().startswith(store.ENV_HEADER)
    assert b'old#test' not in path.read_bytes()
    data = path.read_bytes()
    store.protect_legacy_env(path)
    assert path.read_bytes() == data
    assert parse_env(path) == {'BUFFER_API_KEY': 'old#test', 'OTHER': 'setting'}
    assert set(tmp_path.iterdir()) == {path, tmp_path / '.jojo.lock'}


def test_failed_encryption_leaves_legacy_file_intact(tmp_path, monkeypatch):
    path = tmp_path / '.env'
    original = b'BUFFER_API_KEY="old-test-key"\n'
    path.write_bytes(original)

    def fail(*_args, **_kwargs):
        raise OSError('DPAPI fixture')

    monkeypatch.setattr(store, '_dpapi', fail)
    with pytest.raises(store.CredentialError):
        store.protect_legacy_env(path)
    with pytest.raises(store.CredentialError):
        save_env(path, {'BUFFER_API_KEY': 'new-test-key'})
    assert path.read_bytes() == original
    assert not list(tmp_path.glob('*.tmp'))


def test_unreadable_keys_require_explicit_replacement(tmp_path):
    path = tmp_path / '.env'
    damaged = store.ENV_HEADER + b'not a DPAPI blob\n'
    path.write_bytes(damaged)
    with pytest.raises(store.LockedCredentials):
        parse_env(path)
    with pytest.raises(store.LockedCredentials):
        save_env(path, {'BUFFER_API_KEY': 'replacement'})
    assert path.read_bytes() == damaged
    save_env(path, {'BUFFER_API_KEY': 'replacement'}, replace_locked=True)
    assert parse_env(path) == {'BUFFER_API_KEY': 'replacement'}


def test_tiktok_backend_key_is_migrated_without_changing_other_fields(tmp_path):
    path = tmp_path / 'tiktok-preview.json'
    key = 'backend-test-only'
    settings = {'backend_access_key': key, 'client_key': 'example-client', 'redirect_port': 8765}
    path.write_text(json.dumps(settings), encoding='utf-8')
    assert store.load_tiktok_settings(path) == settings
    protected = json.loads(path.read_bytes())
    assert protected['backend_access_key'].startswith(store.TIKTOK_PREFIX)
    assert key not in path.read_text(encoding='utf-8')
    assert protected['client_key'] == settings['client_key']
    assert protected['redirect_port'] == settings['redirect_port']
    assert store.load_tiktok_settings(path) == settings
