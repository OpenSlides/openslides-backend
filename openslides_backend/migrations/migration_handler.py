import os
from collections.abc import Callable
from typing import Any

from psycopg import Cursor, sql
from psycopg.rows import DictRow

from openslides_backend.migrations.migration_helper import (
    MIGRATIONS_PATH,
    MigrationHelper,
    MigrationState,
)
from openslides_backend.services.postgresql.utils import (
    activate_notify_triggers,
    deactivate_notify_triggers,
)

from ..migrations.exceptions import InvalidMigrationCommand, MigrationException
from ..shared.handlers.base_handler import BaseHandler
from ..shared.interfaces.env import Env
from ..shared.interfaces.logging import LoggingModule
from ..shared.interfaces.services import Services


class MigrationHandler(BaseHandler):

    def __init__(
        self,
        curs: Cursor[DictRow],
        env: Env,
        services: Services,
        logging: LoggingModule,
        version_connection: Any,
        verbose: bool = False,
    ) -> None:
        super().__init__(env, services, logging)
        self.migration_cursor = curs
        self.ver_conn = version_connection
        self.verbose = verbose
        with version_connection.cursor() as ver_curs:
            database_m_idx = MigrationHelper.get_database_migration_index(ver_curs)
        self.pending_migrations = {
            mig: directory
            for mig, directory in MigrationHelper.migrations.items()
            if mig > database_m_idx
        }

    def update_sequence(self, name: str, maximum: int) -> None:
        self.migration_cursor.execute(
            sql.SQL("SELECT setval('{sequence_name}', {maximum});").format(
                sequence_name=sql.SQL(name),
                maximum=maximum,
            )
        )

    def update_sequences(self, get_table_name_func: Callable) -> None:
        """
        Updates all primary keys.
        """
        with self.ver_conn.cursor() as ver_cursor:
            unified_repl_tables = (
                MigrationHelper.get_unified_replace_tables_from_database(ver_cursor)
            )
            # Skip dropped tables
            existing_replace_tables = ver_cursor.execute(
                "SELECT table_name FROM information_schema.tables WHERE table_name = ANY(%s);",
                (
                    [
                        get_table_name_func(collection)
                        for collection in unified_repl_tables
                    ],
                ),
            ).fetchall()

        for entry in existing_replace_tables:
            table_name = entry["table_name"]
            table = sql.Identifier(table_name)
            # update primary keys.
            result = self.migration_cursor.execute(
                sql.SQL("SELECT MAX(id) FROM {table_name};").format(table_name=table)
            ).fetchone()
            if result:
                self.update_sequence(
                    table_name + "_id_seq",
                    result["max"],
                )

    def apply_schema_diff(self, migration_number: int) -> None:
        """Applies the sql diff for the given migration if it exists."""
        try:
            with open(
                os.path.join(
                    MIGRATIONS_PATH,
                    self.pending_migrations[migration_number],
                    "schema_diff.sql",
                )
            ) as f:
                self.migration_cursor.execute(f.read())
        except FileNotFoundError:
            self.logger.warning(
                f"Couldn't find an SQL diff for {migration_number}. This can be intentional."
            )
        except Exception as e:
            raise MigrationException(
                f"Error applying schema diff for {migration_number}: {e}"
            )

    def apply_cleanup_statements(self, migration_number: int) -> None:
        """Applies the sql cleanup statements for the given migration if they exist."""
        try:
            with open(
                os.path.join(
                    MIGRATIONS_PATH,
                    self.pending_migrations[migration_number],
                    "cleanup_statements.sql",
                )
            ) as f:
                self.migration_cursor.execute(f.read())
        except FileNotFoundError:
            self.logger.warning(
                f"Couldn't find an cleanup statements SQL for {migration_number}. This can be intentional."
            )
        except Exception as e:
            raise MigrationException(
                f"Error applying cleanup statements for {migration_number}: {e}"
            )

    def execute_migrations(self) -> None:
        """
        Executes the data_preparation, data_definition, data_manipulation and cleanup
        methods of the migrations stored in self.pending_migrations.
        """
        get_table_name_func: Callable
        max_pending_index = max(self.pending_migrations)
        for index, package_name in self.pending_migrations.items():
            try:
                self.logger.info("Executing migration: " + package_name)
                mig_class = MigrationHelper.get_migration_class(package_name)(
                    self.migration_cursor, self.logger, self.verbose
                )

                # Execute user defined functions or super classes noop.
                if errors := mig_class.check_db_prerequisites():
                    raise MigrationException(
                        self.get_data_integrity_checks_error(package_name[4:], errors)
                    )
                stash = mig_class.data_preparation()
                self.apply_schema_diff(index)
                mig_class.data_definition()
                mig_class.data_manipulation(stash)
                mig_class.cleanup()

                # Proceed deferred triggers before applying cleanup statements
                self.apply_cleanup_statements(index)
                if index == max_pending_index:
                    get_table_name_func = mig_class.get_table_name

                with self.ver_conn.cursor() as ver_curs:
                    MigrationHelper.set_database_migration_info(
                        ver_curs, index, MigrationState.MIGRATION_FINISHED
                    )
            except Exception as e:
                MigrationHelper.migrate_thread_exception = e
                with self.ver_conn.cursor() as ver_curs:
                    MigrationHelper.set_database_migration_info(
                        ver_curs, index, MigrationState.MIGRATION_FAILED
                    )
                raise e

        # Needs to happen before sequence update because the latter circumvents transaction logic.
        self.migration_cursor.connection.commit()
        # This could theoretically set the sequences to values we don't want because this circumvents transaction logic
        self.update_sequences(get_table_name_func)
        with self.ver_conn.cursor() as ver_curs:
            for migration_number in self.pending_migrations:
                MigrationHelper.set_database_migration_info(
                    ver_curs, migration_number, MigrationState.FINALIZED
                )
        self.logger.info(
            f"Migration index was set to {max(self.pending_migrations)}..."
        )

    def pre_check(self) -> None:
        """
        Runs pre-migration checks.
        """
        self.logger.info("Checking migratability ...")
        with self.ver_conn.cursor() as ver_cursor:
            state = MigrationHelper.get_migration_state(ver_cursor)
            match state:
                case MigrationState.MIGRATION_REQUIRED:
                    # Check prerequisites
                    for package_name in self.pending_migrations.values():
                        mig_class = MigrationHelper.get_migration_class(package_name)(
                            self.migration_cursor, self.logger, self.verbose
                        )
                        mig_name = package_name[4:]
                        self.logger.info("Pre check: " + mig_name + " ...")

                        if env_errors := mig_class.check_env_prerequisites():
                            self.logger.info(
                                self.get_pre_checks_error(mig_name, env_errors)
                            )

                        if package_name == next(
                            iter(self.pending_migrations.values())
                        ) and (db_errors := mig_class.check_db_prerequisites()):
                            self.logger.info(
                                self.get_data_integrity_checks_error(
                                    mig_name, db_errors
                                )
                            )

                        if not env_errors and not db_errors:
                            success_string = f"Pre check for migration {mig_name} finished successfully."
                            self.logger.info(success_string)
                            MigrationHelper.write_line(success_string)
                case _:
                    raise MigrationException(
                        f"{state} not allowed when executing pre-check command."
                    )

    def migrate(self) -> None:
        """
        Starts the migration process.
        """
        self.logger.info("Checking migratability ...")
        with self.ver_conn.cursor() as ver_cursor:
            state = MigrationHelper.get_migration_state(ver_cursor)
            match state:
                case MigrationState.MIGRATION_REQUIRED:
                    # Block other migration requests by setting state to preparing.
                    if minimum_required_index := ver_cursor.execute(
                        sql.SQL(
                            "SELECT MIN(migration_index) FROM version WHERE migration_state = %s"
                        ),
                        (MigrationState.MIGRATION_REQUIRED,),
                    ).fetchone():
                        MigrationHelper.set_database_migration_info(
                            ver_cursor,
                            minimum_required_index["min"],
                            MigrationState.MIGRATION_RUNNING,
                        )
                    # Check prerequisites
                    for package_name in self.pending_migrations.values():
                        mig_class = MigrationHelper.get_migration_class(package_name)
                        mig_name = package_name[4:]
                        self.logger.info("Pre check: " + mig_name + " ...")
                        if errors := mig_class(
                            self.migration_cursor, self.logger, self.verbose
                        ).check_env_prerequisites():
                            if minimum_required_index:
                                MigrationHelper.set_database_migration_info(
                                    ver_cursor,
                                    minimum_required_index["min"],
                                    MigrationState.MIGRATION_FAILED,
                                )
                            errors = self.get_pre_checks_error(mig_name, errors)
                            self.logger.info(errors)
                            raise MigrationException(errors)
                    MigrationHelper.write_line("migration started")
                    deactivate_notify_triggers(self.migration_cursor)
                    self.execute_migrations()
                    activate_notify_triggers(self.migration_cursor)
                    MigrationHelper.write_line("migration finished")
                    MigrationHelper.migrate_thread_stream_can_be_closed = True
                case MigrationState.MIGRATION_FINISHED:
                    self.logger.info("Done. About to finish.")
                case MigrationState.FINALIZED:
                    self.logger.info("No migration needed.")
                case MigrationState.MIGRATION_RUNNING:
                    self.logger.info("There is already a migration running.")
                case _:
                    raise MigrationException(
                        f"{state} not allowed when executing migrate command."
                    )

    def execute_command(self, command: str) -> None:
        """
        Low level entry point.
        """
        assert (
            self.migration_cursor and not self.migration_cursor.closed
        ), "Handlers cursor must be initialized."
        if command == "pre-check":
            self.pre_check()
        elif command == "migrate":
            self.migrate()
        elif command == "reset":
            self.reset()
        else:
            raise InvalidMigrationCommand(command)

    def reset(self) -> None:
        """
        Resets the migrations currently in progress and restores the state before the migration.
        """
        self.logger.info("Reset migrations.")
        MigrationHelper.close_migrate_thread_stream()
        MigrationHelper.migrate_thread_exception = None
        # Remove unfinalized migration indices from version table
        with self.ver_conn.cursor() as ver_cursor:
            ver_cursor.execute(
                sql.SQL("DELETE FROM version WHERE migration_index = ANY(%s);"),
                (MigrationHelper.get_unfinalized_indices(ver_cursor),),
            )

    @staticmethod
    def get_pre_checks_error(mig_name: str, errors: str) -> str:
        return f"Pre check for migration {mig_name} failed.\n{errors}"

    @staticmethod
    def get_data_integrity_checks_error(mig_name: str, errors: str) -> str:
        return f"Data integrity check for migration {mig_name} failed.\n{errors}"
