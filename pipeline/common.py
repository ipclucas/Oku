"""Shared paths and small helpers for the Oku pipeline."""
import json
import os
import re
import ssl
import urllib.request
from pathlib import Path

PIPELINE_DIR = Path(__file__).resolve().parent
REPO_ROOT = PIPELINE_DIR.parent
CACHE_DIR = PIPELINE_DIR / "cache"
DATA_DIR = PIPELINE_DIR / "data"
OUT_DIR = PIPELINE_DIR / "out"
CHANNELS_FILE = PIPELINE_DIR / "channels.json"
OVERRIDES_FILE = PIPELINE_DIR / "overrides.json"
LLM_FILE = PIPELINE_DIR / "llm_extractions.json"
TRANSLATIONS_FILE = PIPELINE_DIR / "translations.json"   # {video id: English title}, from a Haiku pass
ALIASES_FILE = PIPELINE_DIR / "aliases.json"
ENV_FILE = REPO_ROOT / ".env"
INSTALL_TARGET = REPO_ROOT / "Oku" / "Resources" / "catalog.json"


def load_json(path, default=None):
    path = Path(path)
    if not path.exists():
        return default
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def save_json(path, obj, indent=2):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=indent)
        f.write("\n")


def load_api_key():
    """Read YOUTUBE_API_KEY from the repo .env (parsed by hand; never printed)."""
    if os.environ.get("YOUTUBE_API_KEY"):
        return os.environ["YOUTUBE_API_KEY"]
    if ENV_FILE.exists():
        for line in ENV_FILE.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            name, _, value = line.partition("=")
            name = name.strip()
            if name.startswith("export "):
                name = name[len("export "):].strip()
            if name == "YOUTUBE_API_KEY":
                return value.strip().strip('"').strip("'")
    raise SystemExit("YOUTUBE_API_KEY not found in %s" % ENV_FILE)


def slugify(text):
    text = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return text or "place"


def load_channels():
    channels = load_json(CHANNELS_FILE, default=None)
    if not channels:
        raise SystemExit("No channels in %s" % CHANNELS_FILE)
    return channels


def ssl_context():
    """python.org builds on macOS ship without CA certs; fall back to the system bundle."""
    ctx = ssl.create_default_context()
    if not ctx.get_ca_certs():
        for cafile in ("/etc/ssl/cert.pem", "/opt/homebrew/etc/ca-certificates/cert.pem"):
            if os.path.exists(cafile):
                return ssl.create_default_context(cafile=cafile)
    return ctx


def urlopen(req, timeout=30):
    return urllib.request.urlopen(req, timeout=timeout, context=ssl_context())
