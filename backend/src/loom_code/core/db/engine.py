from pathlib import Path

from sqlalchemy import URL, Engine, create_engine, event
from sqlalchemy.pool import NullPool

# How long to wait for the other process (API or worker) to finish writing
BUSY_TIMEOUT_SECONDS = 30


def create_sqlite_engine(path: Path, read_only: bool = False) -> Engine:
    """Transactions begin with BEGIN, or BEGIN IMMEDIATE on a connection with the
    `immediate` execution option, which locks the DB first."""
    if read_only:
        url = URL.create(
            "sqlite",
            database=path.resolve().as_uri(),
            query={"mode": "ro", "uri": "true"},
        )
    else:
        url = URL.create("sqlite", database=str(path))
    # A connection per use, like sqlite3, so nothing stays open between them
    engine = create_engine(
        url, poolclass=NullPool, connect_args={"timeout": BUSY_TIMEOUT_SECONDS}
    )

    # sqlite3 would otherwise begin transactions itself, and only before writes
    @event.listens_for(engine, "connect")
    def _connect(dbapi_connection, _):
        dbapi_connection.isolation_level = None

    @event.listens_for(engine, "begin")
    def _begin(connection):
        immediate = connection.get_execution_options().get("immediate")
        connection.exec_driver_sql("BEGIN IMMEDIATE" if immediate else "BEGIN")

    return engine
