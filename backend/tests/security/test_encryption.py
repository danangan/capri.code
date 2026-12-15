import json
import stat
from concurrent.futures import ThreadPoolExecutor

import pytest
from pydantic import SecretStr

from capri.core.db.engine import DatabaseKeyError, connect
from capri.core.db.system_data import SystemDataStore
from capri.core.security.encryption import (
    DecryptionError,
    SecretCipher,
    load_or_create_key,
)
from capri.core.settings.dto import GitHubConfig, LLMProvider, UserConfig
from capri.core.settings.store import open_user_config_store

PROVIDER = LLMProvider(
    name="p", type="openai", api_url="http://llm/v1", api_key="llm-secret"
)


def test_needs_both_the_key_and_the_salt():
    token = SecretCipher(b"k" * 32, b"s" * 32).encrypt("secret")
    assert SecretCipher(b"k" * 32, b"s" * 32).decrypt(token) == "secret"
    for key, salt in [(b"x" * 32, b"s" * 32), (b"k" * 32, b"x" * 32)]:
        with pytest.raises(DecryptionError):
            SecretCipher(key, salt).decrypt(token)


def test_reads_and_writes_backend_go_tokens():
    # Encrypted by backend-go's SecretCipher with the same key and salt
    go_token = "gcm:v1:pYxr-pTBI8Cb4so3knVcvbbor7u3HuxEPR9eqJWOMz2iHk8lyY4"
    cipher = SecretCipher(bytes(range(32)), b"salt")
    assert cipher.decrypt(go_token) == "ghp_secret"
    token = cipher.encrypt("ghp_secret")
    assert token.startswith("gcm:v1:")
    assert "=" not in token
    assert "ghp_secret" not in token


@pytest.mark.parametrize("token", ["", "gAAAAAB-fernet", "gcm:v1:", "gcm:v1:!!!"])
def test_other_tokens_are_refused(token):
    with pytest.raises(DecryptionError):
        SecretCipher(b"k" * 32, b"s" * 32).decrypt(token)


def test_same_value_is_encrypted_differently_each_time():
    cipher = SecretCipher(b"k" * 32, b"s" * 32)
    assert cipher.encrypt("secret") != cipher.encrypt("secret")


def test_salt_is_random_and_created_once(tmp_path):
    salt = SystemDataStore(tmp_path / "a.db").get_or_create_salt()
    assert len(salt) == 32
    assert SystemDataStore(tmp_path / "a.db").get_or_create_salt() == salt
    assert SystemDataStore(tmp_path / "b.db").get_or_create_salt() != salt


def test_key_file_is_private_and_created_once(tmp_path):
    path = tmp_path / "test.key"
    key = load_or_create_key(path)
    assert load_or_create_key(path) == key
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert list(tmp_path.iterdir()) == [path]


def test_damaged_key_file_is_rejected(tmp_path):
    path = tmp_path / "test.key"
    path.touch()
    with pytest.raises(ValueError, match="damaged"):
        load_or_create_key(path)


def test_processes_starting_together_share_the_key_and_salt(tmp_path):
    for i in range(10):
        path = tmp_path / str(i) / "test.db"
        with ThreadPoolExecutor(8) as pool:
            stores = list(pool.map(open_user_config_store, [path] * 8))
        stores[0].save_providers([PROVIDER])
        assert all(store.get_providers() == [PROVIDER] for store in stores)


def test_database_has_no_plaintext_secrets(user_config_store, tmp_path):
    user_config_store.save_providers([PROVIDER])
    user_config_store.save_github(GitHubConfig(api_token="ghp_plaintext"))
    data = (tmp_path / "test.db").read_bytes()
    assert b"llm-secret" not in data
    assert b"ghp_plaintext" not in data
    # SQLCipher encrypts the rest
    assert b"http://llm/v1" not in data
    assert user_config_store.get_github().api_token == SecretStr("ghp_plaintext")


def test_the_database_cant_be_opened_without_its_key(user_config_store, tmp_path):
    user_config_store.save_providers([PROVIDER])
    key = tmp_path / "test.key"
    saved_key = key.read_bytes()
    key.unlink()
    with pytest.raises(DatabaseKeyError, match="without"):
        open_user_config_store(tmp_path / "test.db")
    assert not key.exists()

    key.write_bytes(bytes(32))
    with pytest.raises(DatabaseKeyError, match="key file is different"):
        open_user_config_store(tmp_path / "test.db")

    key.write_bytes(saved_key)
    assert open_user_config_store(tmp_path / "test.db").get_providers() == [PROVIDER]


def test_secrets_can_be_entered_again_after_losing_the_salt(
    user_config_store, tmp_path
):
    user_config_store.save_providers([PROVIDER])
    with connect(tmp_path / "test.db") as conn:
        conn.execute("DELETE FROM system_data")

    store = open_user_config_store(tmp_path / "test.db")
    assert store.get() == UserConfig()
    store.save_providers([PROVIDER])
    assert store.get_providers() == [PROVIDER]


def test_plaintext_secrets_from_older_versions_are_not_used(
    user_config_store, tmp_path, caplog
):
    config = {"github": {"api_token": "old-secret"}}
    with connect(tmp_path / "test.db") as conn:
        conn.execute("INSERT INTO user_config VALUES (1, ?, '')", (json.dumps(config),))
    assert user_config_store.get() == UserConfig()
    assert "github.api_token" in caplog.text
    assert "old-secret" not in caplog.text
