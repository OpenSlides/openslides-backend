import pytest
from psycopg import Connection, sql
from psycopg.rows import DictRow

from openslides_backend.migrations.base import MigrationCursor


def test_migration_queries_do_not_expose_connection(
    db_connection: Connection[DictRow],
) -> None:
    with db_connection.cursor() as curs:
        migration_cursor = MigrationCursor(curs)
        result = migration_cursor.execute(sql.SQL("SELECT %s AS value"), (1,))
        assert result.fetchone() == {"value": 1}
        assert list(migration_cursor.execute("SELECT 2 AS value")) == [{"value": 2}]
        assert migration_cursor.execute("SELECT 3 AS value").fetchall() == [
            {"value": 3}
        ]

        with pytest.raises(RuntimeError, match="connection"):
            migration_cursor.connection
        with pytest.raises(RuntimeError, match="connection"):
            result.connection
