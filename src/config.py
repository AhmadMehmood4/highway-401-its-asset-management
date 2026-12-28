"""Load and validate the collector settings."""

from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[1]
KEY_VARIABLE = "ONTARIO_511_API_KEY"


class ConfigError(ValueError):
    """Raised when a setting is missing or unsafe."""


@dataclass(frozen=True)
class Endpoint:
    """One Ontario 511 endpoint and how often to poll it."""

    name: str
    path: str
    interval_seconds: int
    roadway: str | None = None
    retention: str = "history"


@dataclass(frozen=True)
class Settings:
    """All collector settings."""

    base_url: str
    timeout_seconds: float
    max_attempts: int
    backoff_base_seconds: float
    max_calls: int
    per_seconds: float
    raw_dir: Path
    live_database: Path
    database_refresh_seconds: int
    endpoints: tuple[Endpoint, ...]


def load_settings(path: Path | None = None) -> Settings:
    """Read settings.toml and reject values that would break the API limit."""
    path = path or PROJECT_ROOT / "config" / "settings.toml"
    with open(path, "rb") as handle:
        raw = tomllib.load(handle)

    api = raw["api"]
    endpoints = []
    for name, item in raw["endpoints"].items():
        if item["interval_minutes"] < 1:
            raise ConfigError(f"{name}: interval_minutes must be at least 1")
        if item.get("retention", "history") not in ("history", "latest"):
            raise ConfigError(f"{name}: retention must be history or latest")
        endpoints.append(Endpoint(name, item["path"], int(item["interval_minutes"] * 60),
                                  item.get("roadway"), item.get("retention", "history")))
    if not endpoints:
        raise ConfigError("No endpoints are configured")
    if api["max_attempts"] < 1:
        raise ConfigError("max_attempts must be at least 1")
    if api["max_calls"] / api["per_seconds"] > 10 / 60:
        raise ConfigError("Settings exceed the 511 limit of 10 calls per 60 seconds")

    return Settings(
        base_url=api["base_url"].rstrip("/"),
        timeout_seconds=api["timeout_seconds"],
        max_attempts=api["max_attempts"],
        backoff_base_seconds=api["backoff_base_seconds"],
        max_calls=api["max_calls"],
        per_seconds=api["per_seconds"],
        raw_dir=PROJECT_ROOT / raw["storage"]["raw_dir"],
        live_database=PROJECT_ROOT / raw["storage"]["live_database"],
        database_refresh_seconds=int(raw["storage"]["database_refresh_minutes"] * 60),
        endpoints=tuple(endpoints),
    )


def load_api_key() -> str:
    """Return the developer key from .env or the environment."""
    if (PROJECT_ROOT / ".env.txt").exists() and not (PROJECT_ROOT / ".env").exists():
        raise ConfigError("Found .env.txt. Rename it to .env (Notepad added .txt).")
    load_dotenv(PROJECT_ROOT / ".env")
    key = os.environ.get(KEY_VARIABLE, "").strip().strip('"').strip("'")
    if key in ("", "paste-your-key-here"):
        raise ConfigError(
            f"{KEY_VARIABLE} is not set. Copy .env.example to .env and add your key, "
            "or use --offline to run with the sample files."
        )
    return key
