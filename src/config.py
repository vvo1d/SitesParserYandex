from __future__ import annotations

import os
from typing import Optional
from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # Browser
    headless: bool = Field(default=True)
    browser_type: str = Field(default="chromium")

    # Timing (ms for playwright, sec for delays)
    min_delay: float = Field(default=1.5)
    max_delay: float = Field(default=4.0)
    page_timeout: int = Field(default=60_000)
    nav_timeout: int = Field(default=90_000)
    scroll_pause: float = Field(default=2.0)

    # Retry
    max_retries: int = Field(default=3)
    retry_delay: float = Field(default=5.0)

    # Rate limiting
    requests_per_minute: int = Field(default=20)

    # Proxy
    proxy: Optional[str] = Field(default=None)

    # Output
    output_dir: str = Field(default="output")
    log_level: str = Field(default="INFO")
    log_file: str = Field(default="logs/parser.log")

    # Limits
    max_results: int = Field(default=0)  # 0 = unlimited
    max_concurrent: int = Field(default=1)

    @field_validator("browser_type")
    @classmethod
    def validate_browser(cls, v: str) -> str:
        allowed = {"chromium", "firefox", "webkit"}
        if v not in allowed:
            raise ValueError(f"browser_type must be one of {allowed}")
        return v

    @property
    def results_limit(self) -> Optional[int]:
        return self.max_results if self.max_results > 0 else None


def get_settings() -> Settings:
    return Settings()
