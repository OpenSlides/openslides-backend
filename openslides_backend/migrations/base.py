from collections.abc import Iterator
from typing import Any, NoReturn, Self

from psycopg import Cursor
from psycopg.abc import Params, QueryNoTemplate
from psycopg.rows import DictRow


class MigrationCursor:
    """Give hooks query access without exposing the migration transaction."""

    def __init__(self, cursor: Cursor[DictRow]) -> None:
        self._cursor = cursor

    @property
    def connection(self) -> NoReturn:
        raise RuntimeError("Migration cursors do not expose their connection")

    def execute(self, query: QueryNoTemplate, params: Params | None = None) -> Self:
        # psycopg needs its cursor's connection to adapt query parameters.
        self._cursor.execute(query, params)
        return self

    def fetchone(self) -> DictRow | None:
        return self._cursor.fetchone()

    def fetchall(self) -> list[DictRow]:
        return self._cursor.fetchall()

    def __iter__(self) -> Iterator[DictRow]:
        yield from self._cursor


class BaseMigration:
    """Interface class for all migrations"""

    @staticmethod
    def check_prerequisites(curs: MigrationCursor) -> str:
        """
        This function can be overridden by subclasses in order to implement the desired behavior.
        Purpose:
            Checks all prerequisites for the migration.
        Input:
            cursor
        Returns:
            All errors collected. Empty string otherwise.
        """
        return ""

    @staticmethod
    def data_preparation(curs: MigrationCursor) -> dict[str, Any] | None:
        """
        This function can be overridden by subclasses in order to implement the desired behavior.
        Purpose:
            Save data in helper tables or return it in a dict.
        Input:
            cursor
        """

    @staticmethod
    def data_definition(curs: MigrationCursor) -> None:
        """
        This function can be overridden by subclasses in order to implement the desired behavior.
        Purpose:
            Applies all manual SQL DDL changes necessary.
            (Triggers and views are automatically recreated by the framework.)
        Input:
            cursor
        """

    @staticmethod
    def data_manipulation(curs: MigrationCursor, stash: dict[str, Any] | None) -> None:
        """
        This function can be overridden by subclasses in order to implement the desired behavior.
        Purpose:
            Writes all data changes necessary after the DDL changes.
        Input:
            cursor
            stash: data that was previously stashed by data_preparation.
        """

    @staticmethod
    def cleanup(curs: MigrationCursor) -> None:
        """
        This function can be overridden by subclasses in order to implement the desired behavior.
        Purpose:
            Deletes leftovers of the migration.
        Input:
            cursor
        """
