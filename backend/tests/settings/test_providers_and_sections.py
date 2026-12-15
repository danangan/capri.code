from datetime import UTC, datetime, timedelta

import pytest
from pydantic import SecretStr

from capri.core.db.engine import connect
from capri.core.settings import providers
from capri.core.settings.dto import (
    AgentConfig,
    GitHubConfig,
    GitHubConfigUpdate,
    LLMProvider,
    LLMProviderUpdate,
    QuitWarningConfig,
    SandboxConfig,
    UpdaterConfig,
    WorkerConfig,
)
from capri.core.settings.service import NotFoundError, SettingsError, SettingsService
from capri.core.settings.store import open_user_config_store


@pytest.fixture
def store(tmp_path):
    return open_user_config_store(tmp_path / "settings.db")


@pytest.fixture
def service(store):
    return SettingsService(store)


def provider(name, provider_type, api_url, key="k"):
    return LLMProvider(name=name, type=provider_type, api_url=api_url, api_key=key)


def test_max_concurrent_runs_is_saved_and_defaults_to_one(store):
    assert store.get().worker.max_concurrent_runs == 1
    for runs in (1, 3, 5):
        store.save_worker(WorkerConfig(max_concurrent_runs=runs))
        assert store.get().worker.max_concurrent_runs == runs
    # The agent's own settings keep the worker's
    store.save_agent(AgentConfig())
    assert store.get().worker.max_concurrent_runs == 5


@pytest.mark.parametrize(
    "saved",
    [
        "{}",
        '{"max_concurrent_runs":0}',
        '{"max_concurrent_runs":11}',
        '{"max_concurrent_runs":-2}',
    ],
)
def test_max_concurrent_runs_falls_back_when_it_is_not_valid(store, tmp_path, saved):
    """A database from a version without it, or one edited by hand, falls back to one
    run at a time instead of stopping the worker."""
    store.save_sandbox(SandboxConfig(enabled=True))
    with connect(tmp_path / "settings.db") as conn:
        conn.execute(f"""UPDATE user_config SET config = '{{"worker": {saved}}}'""")
    assert store.get().worker.max_concurrent_runs == 1


@pytest.mark.parametrize(
    ("runs", "valid"), [(-1, False), (0, False), (10, True), (11, False)]
)
def test_update_worker_checks_the_range(service, runs, valid):
    if valid:
        service.update_worker(runs)
    else:
        with pytest.raises(SettingsError, match="from 1 to 10"):
            service.update_worker(runs)


def test_updater_defaults_on_and_its_check_is_once_a_day(store):
    assert store.get().updater.enabled
    now = datetime(2026, 12, 10, 9, tzinfo=UTC)
    for at, claimed in [
        (now, True),
        (now, False),
        (now + timedelta(hours=23, minutes=59), False),
        (now + timedelta(hours=24), True),
    ]:
        assert store.claim_updater_check(at) is claimed, at
    assert store.get().updater.last_checked_at == now + timedelta(hours=24)

    # Saving another section doesn't turn updates back on or reset their daily check
    store.save_updater(UpdaterConfig(enabled=False))
    store.save_sandbox(SandboxConfig(enabled=True))
    assert not store.get().updater.enabled
    assert not store.claim_updater_check(now + timedelta(days=100))


def test_quit_warning_defaults_off_and_is_kept_by_other_settings(store):
    assert not store.get().quit_warning.disabled
    store.save_quit_warning(QuitWarningConfig(disabled=True))
    assert store.get().quit_warning.disabled
    store.save_worker(WorkerConfig(max_concurrent_runs=2))
    assert store.get().quit_warning.disabled


def test_signature_ids_default_on_and_are_kept_by_other_settings(store):
    assert store.signature_ids()
    store.save_github(GitHubConfig(api_token=SecretStr("token"), signature_ids=False))
    assert not store.signature_ids()
    store.save_providers([provider("local", "openai", "http://127.0.0.1:8080/v1")])
    assert not store.signature_ids()


def test_signature_ids_are_on_for_a_github_section_without_them(store):
    store.save_github(GitHubConfig(api_token=SecretStr("token")))
    assert store.signature_ids()


def test_github_token_and_signature_setting_keep_each_other(service, store):
    with pytest.raises(SettingsError, match="Enter the API token"):
        service.update_github(GitHubConfigUpdate(signature_ids=False))
    service.update_github(GitHubConfigUpdate(api_token=SecretStr("token")))
    service.update_github(GitHubConfigUpdate(signature_ids=False))
    github = store.get_github()
    assert github.api_token.get_secret_value() == "token"
    assert github.signature_ids is False


def test_providers_keep_their_keys_encrypted_and_apart(service, store, tmp_path):
    service.add_provider(
        provider("anthropic", "anthropic", "https://api.anthropic.com/v1", "a-key")
    )
    service.add_provider(
        provider(
            "opencode", "opencode-go", "https://opencode.ai/inference/go/v1", "o-key"
        )
    )
    with pytest.raises(SettingsError, match="already has that label"):
        service.add_provider(provider("Anthropic", "openai", "https://x.test/v1"))
    for name in ["has/slash", "has space", "", "-dash"]:
        with pytest.raises(SettingsError):
            service.add_provider(provider(name, "openai", "https://x.test/v1"))

    with connect(tmp_path / "settings.db") as conn:
        [(raw,)] = conn.execute("SELECT config FROM user_config").fetchall()
    assert "a-key" not in raw
    assert "o-key" not in raw

    with pytest.raises(SettingsError, match="required for a new URL"):
        service.update_provider(
            "opencode", LLMProviderUpdate(api_url="https://evil.test/v1")
        )
    service.update_provider(
        "opencode", LLMProviderUpdate(api_url="https://opencode.ai/inference/go/v1")
    )
    service.delete_provider("anthropic")
    with pytest.raises(NotFoundError):
        service.delete_provider("anthropic")
    [kept] = store.get_providers()
    assert (kept.name, kept.type, kept.api_key.get_secret_value()) == (
        "opencode",
        "opencode-go",
        "o-key",
    )


def test_split_model_splits_on_the_first_separator():
    assert providers.split_model("openrouter/anthropic/claude") == (
        "openrouter",
        "anthropic/claude",
    )
    for model in ["gpt-5", "/gpt-5", "openai/"]:
        assert providers.split_model(model) is None


@pytest.mark.parametrize("provider_type", ["", "gemini", "OpenAI"])
def test_providers_need_a_known_type(service, provider_type):
    with pytest.raises(SettingsError, match="The type must be"):
        service.add_provider(provider("p", provider_type, "https://x.test/v1"))


def test_providers_without_a_type_get_one_from_their_url(store):
    store.save_providers(
        [
            provider("oc", "", "https://opencode.ai/zen/v1"),
            provider("local", "", "http://127.0.0.1:8080/v1"),
        ]
    )
    assert [p.type for p in store.get_providers()] == ["opencode-go", "openai"]


def test_provider_type_can_change_and_keeps_the_key(service, store):
    url = "https://llm.example.com/v1"
    service.add_provider(provider("work", "openai", url))
    with pytest.raises(SettingsError):
        service.update_provider("work", LLMProviderUpdate(type="gemini", api_url=url))
    service.update_provider("work", LLMProviderUpdate(type="anthropic", api_url=url))
    service.update_provider("work", LLMProviderUpdate(api_url=url))
    [saved] = store.get_providers()
    assert (saved.type, saved.api_key.get_secret_value()) == ("anthropic", "k")
    with pytest.raises(SettingsError):
        service.update_provider(
            "work",
            LLMProviderUpdate(
                type="opencode-go", api_url="https://opencode.ai/inference/go/v1"
            ),
        )
