"""Validated, local-only application preferences."""

from __future__ import annotations

import json
import os
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, field_validator

from core.device_assessment.model_catalog import MODEL_CATALOG


class ApplicationSettings(BaseModel):
    """Preferences that are consumed by the browser UI or research API."""

    model_config = ConfigDict(extra="forbid")

    preferred_model: str = Field(
        default="qwen3.5:2b",
        min_length=1,
        max_length=160,
        pattern=r"^[A-Za-z0-9][A-Za-z0-9._:/-]*$",
    )
    max_subtasks: int = Field(default=3, ge=1, le=10)
    searxng_enabled: bool = True

    @field_validator("preferred_model")
    @classmethod
    def validate_approved_model(cls, value: str) -> str:
        approved_tags = {item["tag"] for item in MODEL_CATALOG}
        if value not in approved_tags:
            raise ValueError("Choose a model from the application's approved local model catalogue.")
        return value


class ApplicationSettingsStore:
    """Read and atomically save settings in the user's local data directory."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path).expanduser().resolve()

    def load(self) -> ApplicationSettings:
        if not self.path.exists():
            return ApplicationSettings()
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise ValueError("The local settings file could not be read. It was left unchanged.") from exc
        if not isinstance(raw, dict):
            raise ValueError("The local settings file has an invalid format. It was left unchanged.")
        # These behaviours are now always enabled. Ignore their deprecated
        # values in older settings files so other preferences remain usable.
        raw.pop("auto_extract_top_pdf", None)
        raw.pop("save_research_history", None)
        raw.pop("default_research_mode", None)
        raw.pop("searxng_auto_start", None)
        raw.pop("default_export_format", None)
        approved_models = {item["tag"] for item in MODEL_CATALOG}
        if raw.get("preferred_model") not in approved_models:
            # Older versions allowed arbitrary model names in a text field.
            # Move unsupported saved values to the approved default instead
            # of making the entire preferences file unreadable.
            raw["preferred_model"] = "qwen3.5:2b"
        try:
            return ApplicationSettings.model_validate(raw)
        except Exception as exc:
            raise ValueError("The local settings file contains invalid preferences. It was left unchanged.") from exc

    def save(self, settings: ApplicationSettings) -> ApplicationSettings:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_name(self.path.name + ".tmp")
        try:
            with temporary.open("w", encoding="utf-8") as output:
                output.write(settings.model_dump_json(indent=2))
                output.write("\n")
                output.flush()
                os.fsync(output.fileno())
            try:
                temporary.chmod(0o600)
            except OSError:
                pass
            os.replace(temporary, self.path)
            try:
                self.path.chmod(0o600)
            except OSError:
                pass
        except OSError:
            temporary.unlink(missing_ok=True)
            raise
        return settings
