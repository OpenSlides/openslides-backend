from io import StringIO
from unittest.mock import Mock

import pytest
from psycopg import Connection
from psycopg.rows import DictRow

from openslides_backend.migrations.base import BaseMigration, MigrationCursor
from openslides_backend.migrations.migration_helper import (
    MigrationHelper,
    MigrationState,
)
from openslides_backend.migrations.migration_manager import MigrationManager


@pytest.mark.parametrize(
    "hook",
    [
        "check_prerequisites",
        "data_preparation",
        "data_definition",
        "data_manipulation",
        "cleanup",
    ],
)
def test_migration_hook_cannot_commit(
    hook: str, db_connection: Connection[DictRow], monkeypatch: pytest.MonkeyPatch
) -> None:
    class FirstMigration(BaseMigration):
        @staticmethod
        def check_prerequisites(curs: MigrationCursor) -> str:
            curs.execute("UPDATE theme_t SET name = %s WHERE id = 1", ("partial",))
            return ""

    class SecondMigration(BaseMigration):
        pass

    observed = None

    def attempt_commit(curs: MigrationCursor, *args: object) -> None:
        nonlocal observed
        result = curs.execute("SELECT name FROM theme_t WHERE id = 1")
        observed = result.fetchone()
        result.connection.commit()
        raise AssertionError("The migration committed partial data")

    manager = MigrationManager(Mock(), Mock(), Mock())
    migrations = {"mig_first": FirstMigration, "mig_second": SecondMigration}
    monkeypatch.setattr(SecondMigration, hook, staticmethod(attempt_commit))
    monkeypatch.setattr(MigrationHelper, "get_migration_class", migrations.__getitem__)
    monkeypatch.setattr(MigrationHelper, "migrate_thread_stream", StringIO())
    monkeypatch.setattr(MigrationHelper, "migrate_thread_stream_can_be_closed", False)
    monkeypatch.setattr(MigrationHelper, "migrate_thread_exception", None)
    with db_connection.cursor() as curs:
        for index, name in enumerate(migrations, manager.target_migration_index + 1):
            monkeypatch.setitem(MigrationHelper.migrations, index, name)
            MigrationHelper.set_database_migration_info(
                curs, index, MigrationState.MIGRATION_REQUIRED, {}
            )

    manager.execute_migrate_command("migrate", False)

    assert observed == {"name": "partial"}
    assert isinstance(MigrationHelper.migrate_thread_exception, RuntimeError)
    with db_connection.cursor() as curs:
        assert (
            MigrationHelper.get_migration_state(curs) == MigrationState.MIGRATION_FAILED
        )
        assert curs.execute("SELECT name FROM theme_t WHERE id = 1").fetchone() == {
            "name": "OpenSlides Organization"
        }
