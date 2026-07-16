"""M0 foundations: configuration loads correctly and credentials are
sourced from the environment, not from source code."""
import importlib
import os


def test_settings_module_imports_cleanly():
    settings = importlib.import_module("config.settings")
    assert settings.BASE_DIR.exists()


def test_api_keys_come_from_environment(monkeypatch):
    monkeypatch.setenv("ANGEL_ONE_API_KEY", "test-key-123")
    monkeypatch.setenv("ANGEL_ONE_CLIENT_ID", "test-client")
    monkeypatch.setenv("ANGEL_ONE_PASSWORD", "test-pass")
    monkeypatch.setenv("ANGEL_ONE_TOTP", "test-totp")
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "test-token")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "test-chat")

    import config.settings as settings
    importlib.reload(settings)

    assert settings.API_KEYS["angel_one_api_key"] == "test-key-123"
    assert settings.TELEGRAM_CONFIG["bot_token"] == "test-token"
    assert settings.validate_credentials() == []


def test_validate_credentials_flags_placeholders(monkeypatch):
    monkeypatch.setenv("ANGEL_ONE_API_KEY", "your_angel_one_api_key_here")
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "your_telegram_bot_token")

    import config.settings as settings
    importlib.reload(settings)

    problems = settings.validate_credentials(require=["ANGEL_ONE_API_KEY", "TELEGRAM_BOT_TOKEN"])
    assert len(problems) == 2
