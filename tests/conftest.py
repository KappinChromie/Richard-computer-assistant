"""Test safety net: a throwaway home, no real keys, no real keyring, no network, nothing opened."""
import os
import sys
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
HOME = Path(tempfile.mkdtemp(prefix="richard-tests-"))
(HOME / "data").mkdir()
(HOME / "data" / ".migrated").touch()
(HOME / ".keys_imported").touch()                      # never import a developer's real .env
os.environ["RICHARD_HOME"] = str(HOME)
for k in list(os.environ):
    if k.endswith(("_API_KEY", "_API_TOKEN", "_ACCOUNT_ID", "_CLIENT_ID")):
        del os.environ[k]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from richard import keys, paths, storage, tools  # noqa: E402

keys._keyring = lambda: None                            # the real keyring is off limits
WINDOWS = paths.IS_WINDOWS


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    """Every test starts with empty data, and any unexpected network call fails loudly."""
    import requests

    def blocked(*a, **k):
        raise AssertionError(f"unexpected network call: {a[1:3]}")
    monkeypatch.setattr(requests.Session, "request", blocked)
    for f in storage.DATA.glob("*.json*"):
        f.unlink()
    from richard import busy, speaking, stop_task
    for e in (busy, speaking, stop_task):
        e.clear()
    yield


@pytest.fixture(scope="session")
def skills():
    """All skills loaded; returns a function giving a skill module by file name."""
    if not tools.names():
        tools.load_skills(paths.SKILLS_DIR)
    return lambda name: sys.modules[f"skills.{name}"]
