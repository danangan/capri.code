from sqlalchemy import case, delete, select
from sqlalchemy.dialects.sqlite import insert

from ..db.orm import now
from ..db.store import BaseStore, rows_changed
from ..security.encryption import DecryptionError, SecretCipher
from .db_models import VariableRow
from .dto import Variable


class VariableStore(BaseStore):
    """Stores the user's secrets, which are encrypted, and variables, which aren't.
    Doesn't know what they're used for."""

    def __init__(self, path, cipher: SecretCipher):
        super().__init__(path)
        self._cipher = cipher

    def list_variables(self) -> list[dict]:
        """Sorted by name. A secret's value is None."""
        with self._session() as session:
            rows = session.execute(
                select(
                    VariableRow.name,
                    case((VariableRow.secret, None), else_=VariableRow.value).label(
                        "value"
                    ),
                    VariableRow.secret,
                    VariableRow.updated_at,
                ).order_by(VariableRow.name)
            ).mappings()
            return [dict(row) for row in rows]

    def get(self, name: str) -> Variable | None:
        """Raises DecryptionError if it's a secret that can't be decrypted."""
        with self._session() as session:
            row = session.get(VariableRow, name)
        if row is None:
            return None
        if not row.secret:
            return Variable(row.value, secret=False)
        try:
            return Variable(self._cipher.decrypt(row.value), secret=True)
        except DecryptionError as e:
            raise DecryptionError(f"Could not decrypt {name}, save it again") from e

    def save(self, name: str, variable: Variable):
        """Replaces both the value and the type, so a secret can't become a variable
        without entering its value again."""
        value = variable.value
        if variable.secret:
            value = self._cipher.encrypt(value)
        statement = insert(VariableRow).values(
            name=name, value=value, secret=variable.secret, updated_at=now()
        )
        with self._session() as session:
            session.execute(
                statement.on_conflict_do_update(
                    index_elements=[VariableRow.name],
                    set_={
                        "value": statement.excluded.value,
                        "secret": statement.excluded.secret,
                        "updated_at": statement.excluded.updated_at,
                    },
                )
            )

    def delete(self, name: str) -> bool:
        """Returns False if it doesn't exist."""
        with self._session() as session:
            statement = delete(VariableRow).where(VariableRow.name == name)
            return rows_changed(session, statement) > 0
