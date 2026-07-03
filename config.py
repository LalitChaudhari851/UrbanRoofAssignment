"""
Configuration management for DDR Generator.

Uses pydantic-settings for type-safe config with .env file support.
All configuration is centralized here — no magic strings scattered across the codebase.
"""

from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables and .env file."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
    )

    # --- LLM Configuration ---
    groq_api_key: str = ""
    groq_model: str = "llama-3.3-70b-versatile"
    llm_temperature: float = 0.2
    llm_max_retries: int = 3

    # --- Image Extraction ---
    min_image_width: int = 100
    min_image_height: int = 100
    image_quality: int = 85

    # --- Logging ---
    log_level: str = "INFO"

    # --- Paths ---
    output_dir: Path = Path("output")
    temp_dir: Path = Path("temp")

    def ensure_dirs(self) -> None:
        """Create required directories if they don't exist."""
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.temp_dir.mkdir(parents=True, exist_ok=True)


# Singleton instance — import this throughout the application
settings = Settings()
