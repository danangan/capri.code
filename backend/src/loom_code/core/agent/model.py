from collections.abc import Callable

from langchain.chat_models import BaseChatModel, init_chat_model
from pydantic import PrivateAttr

from ..settings.models import LLMConfig


class DynamicChatModel(BaseChatModel):
    resolver: Callable[[], str]
    get_llm_config: Callable[[], LLMConfig]
    session_id: str | None = None
    _cache: dict[str, BaseChatModel] = PrivateAttr(default_factory=dict)

    def _build(self, name):
        llm = self.get_llm_config()
        default_headers = None
        if self.session_id is not None and "opencode" in (llm.api_url or "").lower():
            default_headers = {"x-opencode-session": self.session_id}
        return init_chat_model(
            model_provider="openai",
            model=name,
            base_url=llm.api_url,
            api_key=llm.api_key.get_secret_value(),
            default_headers=default_headers,
        )

    def _resolve(self):
        name = self.resolver()
        if name not in self._cache:
            self._cache[name] = self._build(name)
        return self._cache[name]

    def bind_tools(self, tools, **kwargs):
        return self._resolve().bind_tools(tools, **kwargs)

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        return self._resolve()._generate(
            messages, stop=stop, run_manager=run_manager, **kwargs
        )

    def _stream(self, messages, stop=None, run_manager=None, **kwargs):
        return self._resolve()._stream(
            messages, stop=stop, run_manager=run_manager, **kwargs
        )

    @property
    def _llm_type(self):
        return "dynamic"
