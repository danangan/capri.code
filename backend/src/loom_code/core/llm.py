from collections.abc import Callable

from openai import OpenAI, OpenAIError

from .settings.dto import LLMConfig
from .settings.store import NotConfiguredError

TIMEOUT_SECONDS = 10


class LLMUnavailableError(Exception):
    pass


class LLMNotConfiguredError(LLMUnavailableError):
    pass


def pick_default_model(models: list[str], preferred: str | None = None) -> str | None:
    """The preferred model if the LLM server lists it, otherwise the first one. None if
    it lists none."""
    if preferred in models:
        return preferred
    return models[0] if models else None


class LLMClient:
    """Lists upstream models with the SDK LangChain uses, so the API URL resolves the same way."""

    def __init__(
        self,
        get_config: Callable[[], LLMConfig],
        get_preferred_model: Callable[[], str | None] = lambda: None,
    ):
        self._get_config = get_config
        self._get_preferred_model = get_preferred_model

    def _create_client(self) -> OpenAI:
        config = self._get_config()
        return OpenAI(
            base_url=config.api_url,
            api_key=config.api_key.get_secret_value(),
            timeout=TIMEOUT_SECONDS,
            max_retries=0,
        )

    def list_models(self) -> list[str]:
        try:
            with self._create_client() as client:
                return [model.id for model in client.models.list()]
        except NotConfiguredError as e:
            raise LLMNotConfiguredError(str(e)) from e
        except OpenAIError as e:
            raise LLMUnavailableError(str(e)) from e
        except (AttributeError, ValueError) as e:
            # The SDK doesn't wrap errors from bodies that aren't a JSON model list
            raise LLMUnavailableError(
                "unexpected response from the LLM server, check the API URL in Settings"
            ) from e

    def get_preferred_model(self) -> str | None:
        return self._get_preferred_model()

    def get_default_model(self) -> str:
        """There's no default until the LLM server answers with its models."""
        model = pick_default_model(self.list_models(), self._get_preferred_model())
        if model is None:
            raise LLMUnavailableError("the LLM server doesn't list any models")
        return model
