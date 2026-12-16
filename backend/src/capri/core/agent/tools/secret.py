import json
from collections.abc import Sequence

from ...agent_secret.dto import SecretMeta
from ..binding import ToolBinding, binding
from ..context import AgentContext


def _list_secrets(context: AgentContext, args: dict) -> str:
    return json.dumps(
        [
            {
                "name": secret.name,
                "description": secret.description,
                "set_in_env": secret.set_in_env,
            }
            for secret in context.secret_metas
        ],
        ensure_ascii=False,
        separators=(",", ":"),
    )


def create_secret_tools(metas: Sequence[SecretMeta]) -> list[ToolBinding]:
    """Only when the user saved some. It never returns a value."""
    return [binding("list_secrets", _list_secrets)] if metas else []
