"""M0 foundations: regression guard against hardcoded secrets ever
being reintroduced into source files. This is exactly the defect
found in the Phase 1 audit -- catch it automatically from now on."""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# The literal values that used to be hardcoded in the repo. If any of
# these ever appear again in a tracked .py file, something has regressed.
KNOWN_EXPOSED_SECRETS = [
    "***REDACTED_ANGEL_API_KEY***",
    "***REDACTED_ANGEL_TOTP_SECRET***",
    "***REDACTED_TELEGRAM_BOT_TOKEN***",
]

def _iter_source_files():
    for py_file in ROOT.rglob("*.py"):
        if "tests" in py_file.parts:
            continue
        yield py_file


def test_no_known_exposed_secrets_in_source():
    offenders = []
    for py_file in _iter_source_files():
        text = py_file.read_text(encoding="utf-8", errors="ignore")
        for secret in KNOWN_EXPOSED_SECRETS:
            if secret in text:
                offenders.append((py_file, secret))
    assert offenders == [], f"Hardcoded secret(s) found: {offenders}"


def test_credentials_are_sourced_from_config_not_literals():
    angel_client = (ROOT / "src" / "data" / "angel_one_client.py").read_text()
    assert "API_KEYS[" in angel_client
    assert 'ANGEL_API_KEY = "' not in angel_client

    auto_alert = (ROOT / "auto_alert.py").read_text()
    assert "TELEGRAM_CONFIG[" in auto_alert
    assert 'TELEGRAM_BOT_TOKEN = "' not in auto_alert
