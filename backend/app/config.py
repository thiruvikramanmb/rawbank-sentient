"""Settings. Secrets come only from the .env file and stay in the backend."""
import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / ".env")

DATA_FILE = ROOT / "data" / "RAWBANK_SENTIENT_KB.csv"      # the ONLY data file the app opens
SCHEMA_DIR = ROOT / "data" / "schema"
CACHE_DIR = ROOT / "backend" / "cache"

GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
GROQ_MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-20b")
EMBED_MODEL = "intfloat/multilingual-e5-small"
USE_EMBEDDINGS = os.getenv("USE_EMBEDDINGS", "true").lower() != "false"


def groq_key() -> str | None:
    key = os.getenv("GROQ_API_KEY", "").strip()
    return key if key and not key.startswith("paste") else None
