import os
from pathlib import Path
from typing import Annotated

from pydantic import AliasChoices, Field, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

ENV_FILE = Path(
    os.environ.get("CAPRI_ENV_FILE") or Path(__file__).resolve().parents[3] / ".env"
)
DEFAULT_MAX_INTERRUPTIONS = 6


class Config(BaseSettings):
    """Read from the environment, then CAPRI_ENV_FILE. The names match backend-go's,
    since the app sets them for either backend."""

    model_config = SettingsConfigDict(
        env_file=ENV_FILE, extra="ignore", env_ignore_empty=True
    )

    # The LLM providers, GitHub account and context windows are set in the app, see
    # UserConfigStore and ContextWindowResolver

    gh_author_name: str = "Capri"
    gh_author_email: str = "367173893+capri-bot@users.noreply.github.com"

    debug: bool = False

    # Root of everything Capri stores. The dev app sets CAPRI_DATA_DIR to ~/.capri-dev
    # so it never touches the installed app's data.
    data_dir: Path = Field(
        default_factory=lambda: Path.home() / ".capri",
        validation_alias=AliasChoices("CAPRI_DATA_DIR", "data_dir"),
    )

    # Requests need the API token, but it isn't encrypted, so keep this on localhost
    host: str = "127.0.0.1"
    # Accepted Host headers, comma-separated
    allowed_hosts: Annotated[list[str], NoDecode] = Field(
        default=["127.0.0.1", "localhost"],
        validation_alias=AliasChoices("CAPRI_ALLOWED_HOSTS", "allowed_hosts"),
    )
    port: int = 8000
    cors_origin_regex: str = r"^https?://(localhost|127\.0\.0\.1)(:\d+)?$"

    # capri-go.db is where backend-go kept it, so the app's data stays where it is
    database_path: Path = Field(
        default_factory=lambda data: data["data_dir"] / "data" / "capri-go.db",
        validation_alias=AliasChoices("CAPRI_GO_DATABASE_PATH", "database_path"),
    )

    max_interruptions: int = Field(
        default=DEFAULT_MAX_INTERRUPTIONS,
        validation_alias=AliasChoices("CAPRI_MAX_INTERRUPTIONS", "max_interruptions"),
    )
    """A run fails once it has been interrupted this many times. 0 disables the limit."""

    @field_validator("data_dir")
    @classmethod
    def _expand_home(cls, path: Path) -> Path:
        return path.expanduser()

    @field_validator("allowed_hosts", mode="before")
    @classmethod
    def _split_hosts(cls, value):
        if isinstance(value, str):
            return [host.strip() for host in value.split(",") if host.strip()]
        return value

    @field_validator("max_interruptions", mode="before")
    @classmethod
    def _default_if_invalid(cls, value):
        try:
            number = int(value)
        except TypeError, ValueError:
            return DEFAULT_MAX_INTERRUPTIONS
        return number if number >= 0 else DEFAULT_MAX_INTERRUPTIONS

    @field_validator("database_path")
    @classmethod
    def _resolve_relative_to_env_file(cls, path: Path) -> Path:
        return path if path.is_absolute() else ENV_FILE.parent / path
