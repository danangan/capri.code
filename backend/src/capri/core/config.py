import os
from pathlib import Path

from pydantic import AliasChoices, Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

ENV_FILE = Path(
    os.environ.get("CAPRI_ENV_FILE") or Path(__file__).resolve().parents[3] / ".env"
)


class Config(BaseSettings):
    model_config = SettingsConfigDict(env_file=ENV_FILE, extra="ignore")

    # The LLM server, GitHub account and context windows are set in the app, see
    # UserConfigStore and ContextWindowResolver

    gh_author_name: str = "Capri"
    gh_author_email: str = "capri@users.noreply.github.com"

    debug: bool = False

    # Root of everything capri stores. The dev app sets CAPRI_DATA_DIR to ~/.capri-dev
    # so it never touches the installed app's data.
    data_dir: Path = Field(
        default_factory=lambda: Path.home() / ".capri",
        validation_alias=AliasChoices("CAPRI_DATA_DIR", "data_dir"),
    )

    # api server config
    # Requests need the API token, but it isn't encrypted, so keep this on localhost
    host: str = "127.0.0.1"
    # Accepted Host headers
    allowed_hosts: list[str] = ["127.0.0.1", "localhost"]
    port: int = 8000
    cors_origin_regex: str = r"^https?://(localhost|127\.0\.0\.1)(:\d+)?$"

    database_path: Path = Field(
        default_factory=lambda data: data["data_dir"] / "data" / "capri.db"
    )

    @field_validator("database_path")
    @classmethod
    def _resolve_relative_to_env_file(cls, path: Path) -> Path:
        return path if path.is_absolute() else ENV_FILE.parent / path
