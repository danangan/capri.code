from .dto import Variable
from .store import VariableStore


class VariableNotFoundError(Exception):
    pass


class VariableService:
    """The user's secrets and variables. Doesn't know what they're used for."""

    def __init__(self, variable_store: VariableStore):
        self._variable_store = variable_store

    def list_variables(self) -> list[dict]:
        """Sorted by name. A secret's value is None."""
        return self._variable_store.list_variables()

    def save(self, name: str, variable: Variable):
        """Replaces both the value and the type, so a secret can't become a variable
        without entering its value again."""
        self._variable_store.save(name, variable)

    def delete(self, name: str):
        if not self._variable_store.delete(name):
            raise VariableNotFoundError
