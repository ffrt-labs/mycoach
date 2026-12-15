"""Dev-safe mode (#301): boot with fakes only, never a real credential or `.env`."""

from pathlib import Path

import pytest
from httpx import AsyncClient

from mycoach.coaching.engine import OPERATION_SPECS, CoachingEngine
from mycoach.coaching.llm_client import get_llm_client
from mycoach.coaching.prompt_builder import Operation
from mycoach.coaching.prompt_store import ServedPrompt
from mycoach.coaching.providers.fake import FakeLLMClient
from mycoach.config import Settings
from mycoach.main import app
from mycoach.observability.tracing import NoopTracer, build_tracer
from tests.conftest import test_engine
from tests.conftest import test_session as app_session


@pytest.fixture
def dev_safe(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    """MYCOACH_ENV=dev-safe in a directory whose `.env` holds real-looking credentials."""
    # The suite's conftest.py sets these; dev-safe must pick its own defaults.
    for name in (
        "MYCOACH_OPENROUTER_API_KEY",
        "MYCOACH_LLM_PROVIDER",
        "CLAUDE_CODE_OAUTH_TOKEN",
        "MYCOACH_DB_URL",
    ):
        monkeypatch.delenv(name, raising=False)
    (tmp_path / ".env").write_text(
        "MYCOACH_LLM_PROVIDER=openrouter\nMYCOACH_OPENROUTER_API_KEY=sk-or-real\n"
    )
    monkeypatch.chdir(tmp_path)
    # The suite never reads .env (conftest.py); put it back so dev-safe is what skips it.
    monkeypatch.setitem(Settings.model_config, "env_file", ".env")
    monkeypatch.setenv("MYCOACH_ENV", "dev-safe")
    return tmp_path


class TestSettings:
    def test_dev_safe_never_reads_the_env_file(self, dev_safe: Path) -> None:
        settings = Settings()
        assert settings.dev_safe
        assert settings.openrouter_api_key == ""
        assert settings.llm_provider == "fake"

    @pytest.mark.parametrize(
        "variable",
        [
            "MYCOACH_GARMIN_EMAIL",
            "MYCOACH_GARMIN_PASSWORD",
            "MYCOACH_OPENROUTER_API_KEY",
            "CLAUDE_CODE_OAUTH_TOKEN",
            "LANGFUSE_PUBLIC_KEY",
            "LANGFUSE_SECRET_KEY",
            "MYCOACH_EMAIL_RESEND_API_KEY",
            "MYCOACH_EMAIL_SMTP_HOST",
            "MYCOACH_EMAIL_SMTP_PASSWORD",
        ],
    )
    def test_a_real_credential_in_the_environment_refuses_to_start(
        self, dev_safe: Path, monkeypatch: pytest.MonkeyPatch, variable: str
    ) -> None:
        monkeypatch.setenv(variable, "real-value")
        with pytest.raises(ValueError, match=f"real credentials set: {variable}") as caught:
            Settings()
        assert "real-value" not in str(caught.value)

    def test_a_real_llm_provider_refuses_to_start(
        self, dev_safe: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("MYCOACH_LLM_PROVIDER", "openrouter")
        with pytest.raises(ValueError, match="fake LLM provider only"):
            Settings()

    def test_the_database_defaults_to_a_throwaway_file(self, dev_safe: Path) -> None:
        assert Settings().db_url == "sqlite+aiosqlite:///./dev-safe.db"

    def test_the_fake_provider_is_refused_outside_dev_safe(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.delenv("MYCOACH_ENV", raising=False)
        with pytest.raises(ValueError, match="'fake' is not a recognized provider"):
            Settings(_env_file=None, llm_provider="fake")  # type: ignore[call-arg]


_PROMPT = ServedPrompt(
    system="system", user="user", source="bundled", name="test", bundled_version="v5"
)


class TestFakeProvider:
    def test_dev_safe_coaches_with_the_fake_provider(self, dev_safe: Path) -> None:
        client = get_llm_client()
        assert client.provider_name == "fake"
        assert client.billing == "free-tier"

    @pytest.mark.parametrize("operation", list(Operation))
    async def test_each_canned_reply_passes_production_validation(
        self, operation: Operation
    ) -> None:
        spec = OPERATION_SPECS[operation]
        engine = CoachingEngine(llm_client=FakeLLMClient())
        generation = await engine.generate(spec, prompt=_PROMPT, variables={})
        assert generation.error is None
        assert isinstance(generation.parsed, spec.response_model)
        assert not generation.retried


class TestBoot:
    async def test_langfuse_is_off(self, dev_safe: Path) -> None:
        assert isinstance(build_tracer(Settings()), NoopTracer)

    async def test_boots_without_the_scheduler_and_shows_a_generated_briefing(
        self, dev_safe: Path, monkeypatch: pytest.MonkeyPatch, client: AsyncClient
    ) -> None:
        """From an empty database: the boot itself makes user 1 to brief."""
        monkeypatch.setattr("mycoach.main.engine", test_engine)
        monkeypatch.setattr("mycoach.main.async_session", app_session)
        async with app.router.lifespan_context(app):
            scheduler = await client.get("/api/system/scheduler")
            assert scheduler.json()["running"] is False

            generated = await client.post("/api/coaching/today/generate", params={"force": True})
            assert generated.status_code == 200, generated.text

            dashboard = await client.get("/")
            assert "Dev-safe briefing from the fake LLM provider" in dashboard.text
