from ..binding import ToolBinding, binding
from ..context import AgentContext


def _write_todos(context: AgentContext, args: dict) -> str:
    values = args.get("todos")
    todos = (
        [todo for todo in values if isinstance(todo, dict)]
        if isinstance(values, list)
        else []
    )
    context.todos = todos
    lines = [
        f"[{_text(todo.get('status'))}] {_text(todo.get('content'))}" for todo in todos
    ]
    return "Updated todo list to:\n" + "\n".join(lines)


def _text(value: object) -> str:
    """As Go's %v prints it."""
    return "<nil>" if value is None else str(value)


def write_todos() -> ToolBinding:
    """The plan the agent is following, so longer work shows its steps."""
    return binding("write_todos", _write_todos)
