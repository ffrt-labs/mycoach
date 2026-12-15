"""Hermetic settings for the test suite (#299).

pytest loads this before ``tests/conftest.py``, so it runs before anything imports
``mycoach.database`` (which builds ``Settings`` at import time). The suite then needs no
``.env`` (CI has none) and never reads a local one: that file holds real credentials and
may name a provider that no longer exists. Tests that want other values pass them to
``Settings`` themselves or set them with ``monkeypatch``.
"""

import os

from mycoach.config import Settings

Settings.model_config["env_file"] = None
os.environ["MYCOACH_LLM_PROVIDER"] = "openrouter"
os.environ["MYCOACH_OPENROUTER_API_KEY"] = "sk-or-test-not-a-real-key"
os.environ["MYCOACH_EMAIL_ENABLED"] = "false"
