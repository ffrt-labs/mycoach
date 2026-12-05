import logging
from pathlib import Path

import pytest

from mycoach.config import Settings, announce_email_config


def _settings(**overrides: object) -> Settings:
    """Build Settings with a valid LLM config, so email-focused tests don't trip
    the provider-key validator (or pick up values from a local .env file)."""
    defaults: dict[str, object] = {
        "llm_provider": "claude_code",
        "claude_code_oauth_token": "sk-ant-oat01-test",
    }
    defaults.update(overrides)
    return Settings(**defaults)  # type: ignore[arg-type]


def test_openrouter_is_the_default_provider(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("MYCOACH_LLM_PROVIDER", raising=False)
    settings = Settings(_env_file=None, openrouter_api_key="sk-or-test")  # type: ignore[call-arg]
    assert settings.llm_provider == "openrouter"


def test_openrouter_provider_requires_its_api_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("MYCOACH_OPENROUTER_API_KEY", raising=False)
    with pytest.raises(ValueError, match="MYCOACH_OPENROUTER_API_KEY"):
        Settings(_env_file=None, llm_provider="openrouter")  # type: ignore[call-arg]


def test_openrouter_models_are_configurable(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MYCOACH_OPENROUTER_MODEL_DAILY", "deepseek/deepseek-v4-pro")
    monkeypatch.setenv("MYCOACH_OPENROUTER_MODEL_WEEKLY", "moonshotai/kimi-k3.1-pro")
    settings = Settings(llm_provider="openrouter", openrouter_api_key="sk-or-test")
    assert settings.openrouter_model_daily == "deepseek/deepseek-v4-pro"
    assert settings.openrouter_model_weekly == "moonshotai/kimi-k3.1-pro"


@pytest.mark.parametrize("value", ["", "   "])
def test_empty_openrouter_models_fall_back_to_the_defaults(
    monkeypatch: pytest.MonkeyPatch, value: str
) -> None:
    """The deploy writes both model variables even when the deploy variable is unset."""
    monkeypatch.setenv("MYCOACH_OPENROUTER_MODEL_DAILY", value)
    monkeypatch.setenv("MYCOACH_OPENROUTER_MODEL_WEEKLY", value)
    settings = Settings(_env_file=None, llm_provider="openrouter", openrouter_api_key="sk-or-test")  # type: ignore[call-arg]
    assert settings.openrouter_model_daily == "deepseek/deepseek-v4-pro"
    assert settings.openrouter_model_weekly == "deepseek/deepseek-v4-pro"


def test_removed_anthropic_provider_fails_listing_supported_providers() -> None:
    """A stale MYCOACH_LLM_PROVIDER=anthropic must fail at boot, not at 09:30."""
    with pytest.raises(ValueError, match=r"'anthropic'.*\['claude_code', 'openrouter'\]"):
        Settings(llm_provider="anthropic", openrouter_api_key="sk-or-test")


def test_removed_gemini_provider_fails_listing_supported_providers() -> None:
    with pytest.raises(ValueError, match=r"'gemini'.*\['claude_code', 'openrouter'\]"):
        Settings(llm_provider="gemini", openrouter_api_key="sk-or-test")


def test_claude_code_provider_requires_oauth_token(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CLAUDE_CODE_OAUTH_TOKEN", raising=False)
    with pytest.raises(ValueError, match="CLAUDE_CODE_OAUTH_TOKEN"):
        Settings(llm_provider="claude_code", claude_code_oauth_token="")


def test_claude_code_provider_with_token_defaults_both_tiers_to_sonnet() -> None:
    settings = Settings(llm_provider="claude_code", claude_code_oauth_token="sk-ant-oat01-test")
    assert settings.claude_code_model_daily == "sonnet"
    assert settings.claude_code_model_weekly == "sonnet"


def test_claude_code_token_is_read_from_the_unprefixed_env_var(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The deploy writes the CLI's own variable name, not a MYCOACH_ one."""
    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", "sk-ant-oat01-from-env")
    settings = Settings(llm_provider="claude_code")
    assert settings.claude_code_oauth_token == "sk-ant-oat01-from-env"


def test_claude_code_models_are_configurable(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MYCOACH_CLAUDE_CODE_MODEL_WEEKLY", "opus")
    settings = Settings(llm_provider="claude_code", claude_code_oauth_token="sk-ant-oat01-test")
    assert settings.claude_code_model_daily == "sonnet"
    assert settings.claude_code_model_weekly == "opus"


def test_unknown_provider_fails() -> None:
    with pytest.raises(ValueError, match="MYCOACH_LLM_PROVIDER"):
        Settings(llm_provider="openai", openrouter_api_key="sk-or-test")


# --- Email startup validation ---------------------------------------------


def test_email_enabled_without_backend_fails() -> None:
    with pytest.raises(ValueError, match="MYCOACH_EMAIL_RESEND_API_KEY.*MYCOACH_EMAIL_SMTP_HOST"):
        _settings(
            email_enabled=True,
            email_to="me@example.com",
            email_resend_api_key="",
            email_smtp_host="",
        )


def test_email_enabled_without_recipient_fails() -> None:
    with pytest.raises(ValueError, match="MYCOACH_EMAIL_TO"):
        _settings(email_enabled=True, email_to="", email_resend_api_key="re_test")


def test_email_enabled_with_resend_backend_is_valid() -> None:
    settings = _settings(
        email_enabled=True,
        email_to="me@example.com",
        email_resend_api_key="re_test",
        email_smtp_host="",
    )
    assert settings.email_enabled is True


def test_email_enabled_with_smtp_backend_is_valid() -> None:
    settings = _settings(
        email_enabled=True,
        email_to="me@example.com",
        email_resend_api_key="",
        email_smtp_host="smtp.example.com",
    )
    assert settings.email_enabled is True


def test_email_disabled_is_valid_without_backend() -> None:
    settings = _settings(
        email_enabled=False,
        email_to="",
        email_resend_api_key="",
        email_smtp_host="",
    )
    assert settings.email_enabled is False


def test_announce_email_config_warns_when_disabled(caplog: pytest.LogCaptureFixture) -> None:
    settings = _settings(email_enabled=False, email_to="", email_resend_api_key="")
    with caplog.at_level(logging.WARNING, logger="mycoach.config"):
        announce_email_config(settings)
    assert any(record.levelno == logging.WARNING for record in caplog.records)
    assert "no" in caplog.text.lower() and "email" in caplog.text.lower()


def test_announce_email_config_silent_when_enabled(caplog: pytest.LogCaptureFixture) -> None:
    settings = _settings(
        email_enabled=True,
        email_to="me@example.com",
        email_resend_api_key="re_test",
    )
    with caplog.at_level(logging.WARNING, logger="mycoach.config"):
        announce_email_config(settings)
    assert not any(record.levelno == logging.WARNING for record in caplog.records)


def test_stale_hevy_credentials_do_not_break_boot(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """The Hevy importer is gone (#284), but old .env files and deploys still carry its keys."""
    env_file = tmp_path / ".env"
    env_file.write_text(
        "MYCOACH_HEVY_EMAIL=athlete@example.com\n"
        "MYCOACH_HEVY_PASSWORD=hunter2\n"
        "MYCOACH_OPENROUTER_API_KEY=sk-or-test\n"
    )
    monkeypatch.setenv("MYCOACH_HEVY_EMAIL", "athlete@example.com")
    monkeypatch.setenv("MYCOACH_HEVY_PASSWORD", "hunter2")
    monkeypatch.delenv("MYCOACH_OPENROUTER_API_KEY", raising=False)

    settings = Settings(_env_file=env_file, llm_provider="openrouter")  # type: ignore[call-arg]

    assert settings.openrouter_api_key == "sk-or-test"
