from pathlib import Path

import sqlcipher3
from sqlalchemy import Engine, create_engine, event
from sqlalchemy.pool import NullPool

from ..security.encryption import database_key

# How long to wait for the other process (API or worker) to finish writing
BUSY_TIMEOUT_SECONDS = 30

# The first bytes of a database that isn't encrypted
PLAINTEXT_HEADER = b"SQLite format 3\x00"


class DatabaseKeyError(Exception):
    pass


def is_plaintext(path: Path) -> bool:
    if not path.exists():
        return False
    with path.open("rb") as file:
        return file.read(len(PLAINTEXT_HEADER)) == PLAINTEXT_HEADER


def connect(
    path: Path, read_only: bool = False, key: str | None = None
) -> sqlcipher3.Connection:
    """Opens the DB, encrypted with SQLCipher, in autocommit mode. `key` defaults to
    the one from the key file named after `path`."""
    if key is None:
        key_path = path.with_suffix(".key")
        # Creating another key would make the DB look damaged instead
        has_data = path.exists() and path.stat().st_size > 0
        if not key_path.exists() and (read_only or has_data):
            raise DatabaseKeyError(f"{path} can't be decrypted without {key_path}")
        key = database_key(path)
    if read_only:
        conn = sqlcipher3.connect(
            f"{path.resolve().as_uri()}?mode=ro",
            uri=True,
            timeout=BUSY_TIMEOUT_SECONDS,
            isolation_level=None,
        )
    else:
        conn = sqlcipher3.connect(
            path, timeout=BUSY_TIMEOUT_SECONDS, isolation_level=None
        )
    # Must come first
    conn.execute(f'PRAGMA key = "{key}"')
    try:
        conn.execute("SELECT count(*) FROM sqlite_master")
    except sqlcipher3.DatabaseError as e:
        conn.close()
        raise DatabaseKeyError(
            f"{path} can't be decrypted: its key file is different, or it's damaged"
        ) from e
    return conn


def create_sqlite_engine(path: Path, read_only: bool = False) -> Engine:
    """Transactions begin with BEGIN, or BEGIN IMMEDIATE on a connection with the
    `immediate` execution option, which locks the DB first."""
    # A connection per use, so nothing stays open between them
    engine = create_engine(
        "sqlite://",
        module=sqlcipher3,
        creator=lambda: connect(path, read_only),
        poolclass=NullPool,
    )

    # The driver would otherwise begin transactions itself, and only before writes
    @event.listens_for(engine, "connect")
    def _connect(dbapi_connection, _):
        dbapi_connection.isolation_level = None

    @event.listens_for(engine, "begin")
    def _begin(connection):
        immediate = connection.get_execution_options().get("immediate")
        connection.exec_driver_sql("BEGIN IMMEDIATE" if immediate else "BEGIN")

    return engine
