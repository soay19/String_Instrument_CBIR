"""Load local settings without overriding explicitly configured environment variables."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
settings = ROOT / ".env"
if settings.is_file():
    for line in settings.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        key, separator, value = line.partition("=")
        if separator and key.strip() in {"DATABASE_URL", "DATASET_DIR"}:
            os.environ.setdefault(key.strip(), value.strip().strip("\"'"))
