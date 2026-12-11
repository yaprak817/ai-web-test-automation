"""Central environment-backed configuration."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()


@dataclass(frozen=True)
class Settings:
    """Runtime settings, deliberately kept independent of host environments."""

    data_dir: Path = Path(os.getenv("DATA_DIR", "/data"))
    app_port: int = int(os.getenv("APP_PORT", "8000"))
    log_level: str = os.getenv("LOG_LEVEL", "INFO").upper()
    max_concurrent_runs: int = max(1, min(4, int(os.getenv("MAX_CONCURRENT_RUNS", "2"))))
    openai_api_key: str | None = os.getenv("OPENAI_API_KEY") or None
    openai_model: str = os.getenv("OPENAI_MODEL", "gpt-6.2-astra")
    ollama_base_url: str = os.getenv("OLLAMA_BASE_URL", "http://ollama:11434").rstrip("/")
    ollama_model: str = os.getenv("OLLAMA_MODEL", "qwen3:1.7b")
    ollama_fallback_model: str | None = os.getenv("OLLAMA_FALLBACK_MODEL") or None
    ollama_context_length: int = max(512, min(4096, int(os.getenv("OLLAMA_CONTEXT_LENGTH", "4096"))))
    ollama_request_timeout: float = max(10.0, min(180.0, float(os.getenv("OLLAMA_REQUEST_TIMEOUT", "90"))))
    request_delay_seconds: float = 0.35
    navigation_timeout_ms: int = 15_000

    @property
    def database_path(self) -> Path:
        return self.data_dir / "database" / "runs.sqlite3"

    @property
    def reports_dir(self) -> Path:
        return self.data_dir / "reports"

    @property
    def screenshots_dir(self) -> Path:
        return self.data_dir / "screenshots"

    @property
    def logs_dir(self) -> Path:
        return self.data_dir / "logs"

    def ensure_directories(self) -> None:
        """Create persistent runtime directories beneath the data mount."""
        for directory in (self.database_path.parent, self.reports_dir, self.screenshots_dir, self.logs_dir):
            directory.mkdir(parents=True, exist_ok=True)


settings = Settings()
