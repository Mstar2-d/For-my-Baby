"""Tiny .env loader (no extra packages needed).

Loads KEY=VALUE lines from a .env file next to this script into os.environ.
Existing environment variables always win — so Render dashboard environment
variables override .env, and .env is never used on Render unless you create it.

Put local secrets in .env and NEVER commit it (.env is listed in .gitignore).
"""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def _parse_value(raw):
    raw = raw.strip()
    if len(raw) >= 2 and raw[0] == raw[-1] and raw[0] in ("'", '"'):
        return raw[1:-1]
    # Strip unquoted trailing comments like: KEY=value  # comment
    if " #" in raw:
        raw = raw.split(" #", 1)[0].rstrip()
    return raw


def load_dotenv(path=None, override=False):
    """Loads a .env file if it exists. Returns how many variables were set."""
    env_path = Path(path) if path else ROOT / ".env"
    if not env_path.exists():
        return 0
    count = 0
    try:
        lines = env_path.read_text(encoding="utf-8-sig").splitlines()
    except OSError:
        return 0
    for line in lines:
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[len("export "):].strip()
        if "=" not in line:
            continue
        key, raw_value = line.split("=", 1)
        key = key.strip()
        if not key or not (key[0].isalpha() or key[0] == "_") or not key.replace("_", "a").isalnum():
            continue
        if not override and key in os.environ:
            continue
        os.environ[key] = _parse_value(raw_value)
        count += 1
    return count


def set_dotenv(updates, path=None):
    """Creates or updates keys in a .env file while preserving other lines."""
    env_path = Path(path) if path else ROOT / ".env"
    existing = []
    if env_path.exists():
        existing = env_path.read_text(encoding="utf-8-sig").splitlines()

    remaining = dict(updates)
    out = []
    for line in existing:
        stripped = line.strip()
        key = None
        if "=" in stripped and not stripped.startswith("#"):
            k = stripped[len("export "):].strip() if stripped.startswith("export ") else stripped
            key = k.split("=", 1)[0].strip()
        if key and key in remaining:
            out.append(f"{key}={remaining.pop(key)}")
        else:
            out.append(line)

    for key, value in remaining.items():
        out.append(f"{key}={value}")

    env_path.write_text("\n".join(out) + "\n", encoding="utf-8")
    for key, value in updates.items():
        os.environ[key] = str(value)
