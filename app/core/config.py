"""Application settings, read from environment variables (and an optional .env file).

Owner: A. Never put a real secret in this file or in Git. See .env.example.
"""
from __future__ import annotations

import os
import secrets
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parents[2]
load_dotenv(BASE_DIR / ".env")


def _bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    # Where the SQLite file and private uploads live (outside app/ui/static, never served directly)
    data_dir: Path = field(default_factory=lambda: Path(os.environ.get("MIZAN_DATA_DIR", BASE_DIR / "data")))
    # Signs the session cookie. If unset, a random key is generated at each start (sessions reset on restart).
    secret_key: str = field(default_factory=lambda: os.environ.get("MIZAN_SECRET_KEY") or secrets.token_urlsafe(48))
    # LLM runtime. Provider: "ollama" (default, local / team laptop), "openai_compat" (Gemini, Groq...), "anthropic"
    llm_provider: str = field(default_factory=lambda: os.environ.get("MIZAN_LLM_PROVIDER", "ollama").strip().lower())
    llm_base_url: str = field(default_factory=lambda: os.environ.get("MIZAN_LLM_BASE_URL", "http://127.0.0.1:11434/v1"))
    llm_api_key: str = field(default_factory=lambda: os.environ.get("MIZAN_LLM_API_KEY", ""))  # empty for Ollama
    llm_model: str = field(default_factory=lambda: os.environ.get(
        "MIZAN_MODEL", "claude-opus-5-5" if os.environ.get("MIZAN_LLM_PROVIDER", "ollama").strip().lower() == "anthropic"
        else "qwen3:8b"))
    llm_vision_model: str = field(default_factory=lambda: os.environ.get("MIZAN_VISION_MODEL", ""))  # "" = same model
    anthropic_api_key: str = field(default_factory=lambda: os.environ.get("ANTHROPIC_API_KEY", ""))
    llm_effort: str = field(default_factory=lambda: os.environ.get("MIZAN_EFFORT", "medium"))  # anthropic only
    agent_max_steps: int = field(default_factory=lambda: int(os.environ.get("MIZAN_AGENT_MAX_STEPS", "12")))
    agent_timeout_s: int = field(default_factory=lambda: int(os.environ.get("MIZAN_AGENT_TIMEOUT_S", "180")))
    # Upload limits
    max_upload_bytes: int = field(default_factory=lambda: int(os.environ.get("MIZAN_MAX_UPLOAD_MB", "10")) * 1024 * 1024)
    max_pdf_pages: int = 20
    max_image_pixels: int = 40_000_000
    # Cookie: set MIZAN_HTTPS=1 when served behind HTTPS
    https_only: bool = field(default_factory=lambda: _bool("MIZAN_HTTPS", False))

    @property
    def db_path(self) -> Path:
        return self.data_dir / "mizan.sqlite3"

    @property
    def upload_dir(self) -> Path:
        return self.data_dir / "uploads"

    @property
    def export_dir(self) -> Path:
        return self.data_dir / "exports"


settings = Settings()
for _d in (settings.data_dir, settings.upload_dir, settings.export_dir):
    _d.mkdir(parents=True, exist_ok=True)
