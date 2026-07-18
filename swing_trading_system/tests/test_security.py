"""M0 foundations: regression guard against hardcoded secrets ever
being reintroduced into source files. This is exactly the defect
found in the Phase 1 audit -- catch it automatically from now on.

Final Acceptance Audit follow-up (Issue 1): this file used to store the
actual exposed secret values as a plaintext KNOWN_EXPOSED_SECRETS list.
That meant every commit touching this file re-embedded the real,
still-unrotated credential values in git-tracked source -- exactly the
kind of live exposure the audit's history purge was trying to eliminate.
Storing SHA-256 hashes instead preserves the same regression-detection
behavior (any of these three specific known-bad literal strings
reappearing anywhere in tracked source still fails this test) without
ever writing the plaintext values into a git-tracked file again.
"""
import hashlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# SHA-256 hashes of the literal values that used to be hardcoded in the
# repo (Angel One API key, Angel One TOTP secret, Telegram bot token).
# These are precomputed digests -- hashes, not the plaintext values
# themselves -- so the plaintext is never written into a tracked file.
KNOWN_EXPOSED_SECRET_HASHES = {
    "c82d01326bf070f667e6f70a5df5f7dc488af0f39f9f604ffef1b7f939052a9c",  # Angel One API key
    "6d41e688f8dfc5cb2d4175b3f836d4578721cfd845a077ce2c3841c50817ef20",  # Angel One TOTP secret
    "056d30c580ccfa9676d174ebc1cc315a718609a47aacce4dbc93a6aef06fc79d",  # Telegram bot token
}


def _iter_source_files():
    for py_file in ROOT.rglob("*.py"):
        if "tests" in py_file.parts:
            continue
        yield py_file


def _candidate_tokens(text):
    """Yield quoted-string literals from a source file -- the shape a
    hardcoded secret assignment (`X = "..."`) would take. Cheap and
    approximate on purpose: this only needs to catch the exact three
    known-bad values, not do general secret scanning."""
    token = []
    in_string = False
    quote_char = None
    for ch in text:
        if in_string:
            if ch == quote_char:
                yield "".join(token)
                token = []
                in_string = False
            else:
                token.append(ch)
        elif ch in ("'", chr(34)):
            in_string = True
            quote_char = ch


def test_no_known_exposed_secrets_in_source():
    offenders = []
    for py_file in _iter_source_files():
        text = py_file.read_text(encoding="utf-8", errors="ignore")
        for tok in _candidate_tokens(text):
            if hashlib.sha256(tok.encode("utf-8", errors="ignore")).hexdigest() in KNOWN_EXPOSED_SECRET_HASHES:
                offenders.append((py_file, "<redacted -- matches a known-exposed secret hash>"))
    assert offenders == [], f"Hardcoded secret(s) found: {offenders}"


def test_credentials_are_sourced_from_config_not_literals():
    angel_client = (ROOT / "src" / "data" / "angel_one_client.py").read_text()
    assert "API_KEYS[" in angel_client
    assert 'ANGEL_API_KEY = "' not in angel_client

    auto_alert = (ROOT / "auto_alert.py").read_text()
    assert "TELEGRAM_CONFIG[" in auto_alert
    assert 'TELEGRAM_BOT_TOKEN = "' not in auto_alert
