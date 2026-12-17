import os
import re
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from json import dumps as json_dumps
from threading import Lock
from typing import Any, NewType, Union, cast
from unittest import TestCase
from unittest.mock import DEFAULT as mockdefault
from unittest.mock import MagicMock, Mock, patch
from zoneinfo import ZoneInfo

import pytest
from psycopg import Cursor, sql
from psycopg.rows import DictRow

from openslides_backend.http.application import OpenSlidesBackendWSGIApplication
from openslides_backend.http.views import ActionView
from openslides_backend.migrations.migration_helper import (
    MIGRATIONS_PATH,
    MIN_NON_REL_MIGRATION,
    MigrationHelper,
    MigrationState,
)
from openslides_backend.migrations.migration_manager import MigrationManager
from openslides_backend.models.fields import (
    DecimalField,
    Field,
    JSONField,
    TimestampField,
)
from openslides_backend.services.postgresql.create_schema import create_schema
from openslides_backend.services.postgresql.db_connection_handling import (
    get_new_os_conn,
)
from openslides_backend.services.postgresql.utils import deactivate_notify_triggers
from openslides_backend.shared.exceptions import BadCodingException
from openslides_backend.shared.filters import BaseSqlQueryHelper, Filter, SqlArguments
from openslides_backend.shared.patterns import (
    Collection,
    Id,
    fqid_from_collection_and_id,
)
from openslides_backend.shared.typing import ModelMap, PartialModel
from openslides_backend.shared.util import ONE_ORGANIZATION_FQID
from tests.conftest import get_rel_db_table_names
from tests.conftest_helper import generate_sql_for_test_initiation
from tests.system.util import create_action_test_application, get_route_path

DEPR_SQL_PATH = os.path.realpath(
    os.path.join(os.getcwd(), "tests", "system", "migrations", "deprecated_schema.sql")
)
MIGRATIONS_URL = get_route_path(ActionView.migrations_route)

_TableFullQualifiedId = NewType("_TableFullQualifiedId", str)
TableFullQualifiedId = Union[str, _TableFullQualifiedId]  # meeting_t/5


@dataclass
class AssertFieldData:
    table_name: str
    field_name: str
    postgres_type: str
    table_fields: dict[str, dict[str, Any]] | None = None
    is_identity: bool = False
    is_nullable: bool = True
    default: str | None = None
    max_len: int | None = None
    fk_to_table_name: str | None = None
    enum_name: str | None = None


class BaseMigrationTestCase(TestCase):
    # has to be set by subclass
    migration_number: int

    # defaults, can be overridden by subclass
    MAX_WAIT = 15

    # internally calculated variables
    migration_dir_list: list[str]
    app: OpenSlidesBackendWSGIApplication

    def setUp(self) -> None:
        """
        Does not call super class to prevent usage of client and so forth.
        """
        # Create services
        self.app = create_action_test_application()
        self.logger = cast(MagicMock, self.app.logger)
        self.logger.getLogger.return_value = self.logger

        # Set up state before migration 100

        self.apply_test_relational_schema()

        self.migrate_previous()

        # Only migrate tested migration in following test.
        patcher = patch(
            "os.listdir",
            return_value=self.migration_dir_list,
        )
        patcher.start()
        self.addCleanup(patcher.stop)

    def cleanup_helper_class(self) -> None:
        if MigrationHelper.migrate_thread:
            self.wait_for_migration_thread(15)
            MigrationHelper.migrate_thread = None
        MigrationHelper.migrate_thread_exception = None
        if MigrationHelper.migrate_thread_stream:
            MigrationHelper.migrate_thread_stream_can_be_closed = True
            MigrationHelper.close_migrate_thread_stream()

    def tearDown(self) -> None:
        self.cleanup_helper_class()
        super().tearDown()

    @classmethod
    def setUpClass(cls) -> None:
        cls.prepare_mig_100_environment()
        cls.migration_dir_list = [
            f
            for f in os.listdir(MIGRATIONS_PATH)
            if re.match("mig_\\d{4}", f[:8]) and int(f[4:8]) <= cls.migration_number
        ]

    @classmethod
    def tearDownClass(cls) -> None:
        for key in ["MIG0100_I_READ_DOCS", "MIG0100_TIMEZONE"]:
            if os.getenv(key):
                del os.environ[key]

        cls.apply_fresh_relational_schema()
        super().tearDownClass()

    def create_migration_manager_with_logger(self) -> MigrationManager:
        return MigrationManager(Mock(), Mock(), self.logger)

    def create_migration_manager(self) -> MigrationManager:
        return MigrationManager(Mock(), Mock(), Mock())

    @staticmethod
    def migrate(manager: MigrationManager) -> dict[str, Any]:
        return manager.handle_request({"cmd": "migrate", "verbose": True})

    def make_migration_request(
        self,
        manager: MigrationManager,
        fail: bool = False,
        custom_fail_error: str | None = None,
    ) -> dict[str, Any]:
        response = self.migrate(manager)
        if not fail:
            assert (
                response["status"] != MigrationState.MIGRATION_FAILED
            ), f"Migration failed with message: {response['exception']}."
        self.wait_for_migration_thread(self.MAX_WAIT)
        stats = self.get_stats(manager)["stats"]
        if fail:
            assert stats["status"] == MigrationState.MIGRATION_FAILED, (
                custom_fail_error or "Expected migration to fail"
            )
        else:
            assert (
                stats["status"] == MigrationState.FINALIZED
            ), f"Migration failed with message: {stats['exception']}."
        return stats

    @staticmethod
    def run_pre_checks(manager: MigrationManager) -> dict[str, Any]:
        return manager.handle_request({"cmd": "pre-check", "verbose": True})

    @staticmethod
    def get_stats(manager: MigrationManager) -> dict[str, Any]:
        return manager.handle_request({"cmd": "stats", "verbose": True})

    def set_up_organization(self) -> None:
        self.create_entries(
            {
                ONE_ORGANIZATION_FQID: {"name": "Intevation", "theme_id": 1},
                "theme/1": {"name": "standard theme"},
            }
        )

    @staticmethod
    def prepare_mig_100_environment() -> None:
        """Sets environment variables required for migration 100"""
        os.environ["MIG0100_TIMEZONE"] = "Europe/Berlin"
        os.environ["MIG0100_I_READ_DOCS"] = "YES"

    @staticmethod
    def apply_test_relational_schema() -> None:
        """
        Creates old idempotent key-value-store schema and relational schema on top.
        Also deactivates notify triggers.
        """
        with get_new_os_conn() as conn:
            with conn.cursor() as curs:
                curs.execute("DROP SCHEMA public CASCADE;")
                curs.execute("CREATE SCHEMA public;")
                curs.execute(open(DEPR_SQL_PATH).read())

                # Write migration index like legacy migrations expected to apply initial schema correctly.
                curs.execute(
                    f"INSERT INTO positions (timestamp, user_id, migration_index) VALUES ('2026-06-04', 1, {MIN_NON_REL_MIGRATION + 1})"
                )
        create_schema()

    @staticmethod
    def apply_fresh_relational_schema() -> None:
        """
        Creates fresh relational schema and deactivates notify triggers.
        """
        with get_new_os_conn() as conn:
            with conn.cursor() as curs:
                curs.execute("DROP SCHEMA public CASCADE;")
                curs.execute("CREATE SCHEMA public;")
        # Uses current schema because schema is fresh.
        create_schema()
        with get_new_os_conn() as conn:
            with conn.cursor() as curs:
                table_names = get_rel_db_table_names(curs)
                curs.execute(generate_sql_for_test_initiation(tuple(table_names)))
                deactivate_notify_triggers(curs)

    def wait_for_lock(self, wait_lock: Lock, indicator_lock: Lock) -> Callable:
        """
        wait_lock is intended to be waited upon and should be unlocked in the test when needed.
        indicator_lock is used as an indicator that the thread is waiting for the wait_lock and must
        be in locked state.
        Intended for replacing MigrationHelper.write_line by a mock.
        """

        def _wait_for_lock(*args: Any, **kwargs: Any) -> mockdefault:
            assert (
                MigrationHelper.migrate_thread_stream
            ), "migrate_thread_stream not initialized by migration framework."
            MigrationHelper.migrate_thread_stream.write(args[0] + "\n")
            if args[0] == "migration started":
                indicator_lock.release()
                wait_lock.acquire()
            return mockdefault

        return _wait_for_lock

    def migrate_previous(self) -> dict[str, Any]:
        """
        Executes the `migrate` command using a MigrationManager.
        Waits for thread execution.
        """
        # Migrate to state before tested migration.
        if filenames := [
            f
            for f in os.listdir(MIGRATIONS_PATH)
            if re.match("mig_\\d{4}", f[:8]) and int(f[4:8]) < self.migration_number
        ]:
            with patch("os.listdir", return_value=filenames):
                manager = self.create_migration_manager()
                result = manager.handle_request({"cmd": "migrate", "verbose": True})
                self.cleanup_helper_class()
                with get_new_os_conn() as conn:
                    with conn.cursor() as curs:
                        MigrationHelper.assert_migration_index(curs)
        else:
            result = {}

        return result

    def get_table_exists(self, curs: Cursor[DictRow], table_name: str) -> bool:
        return cast(
            dict[str, Any],
            curs.execute(
                f"SELECT EXISTS(SELECT 1 FROM information_schema.tables WHERE table_name = '{table_name}') AS exists;"
            ).fetchone(),
        )["exists"]

    def assert_table_exists(self, curs: Cursor[DictRow], table_name: str) -> None:
        assert self.get_table_exists(curs, table_name)

    def assert_table_not_exists(self, curs: Cursor[DictRow], table_name: str) -> None:
        assert not self.get_table_exists(curs, table_name)

    def get_trigger_exists(self, curs: Cursor[DictRow], trigger_name: str) -> bool:
        return cast(
            dict[str, Any],
            curs.execute(
                f"SELECT EXISTS(SELECT 1 FROM information_schema.triggers WHERE trigger_name = '{trigger_name}') AS exists;"
            ).fetchone(),
        )["exists"]

    def assert_enum_exists(
        self,
        curs: Cursor[DictRow],
        enum_name: str,
        enum_content: list[str],
    ) -> None:
        type_data = curs.execute(
            f"SELECT t.typname, array_agg(e.enumlabel) AS content FROM pg_type t JOIN pg_enum e ON t.oid = e.enumtypid WHERE typname='{enum_name}' GROUP BY t.typname;"
        ).fetchall()
        assert len(type_data) == 1
        assert type_data[0]["typname"] == enum_name
        assert sorted(type_data[0]["content"]) == sorted(enum_content)

    def assert_id_field_exists(
        self,
        curs: Cursor[DictRow],
        table_name: str,
        table_fields: dict[str, dict[str, Any]] | None = None,
    ) -> None:
        self.assert_field_exists(
            curs,
            table_name,
            "id",
            "integer",
            table_fields,
            is_identity=True,
            is_nullable=False,
        )

    def get_find_fk_constraint_name_condition(
        self,
        field_data: AssertFieldData,
    ) -> str:
        """
        Needs to be overridden by subclass to define whatever
        query condition should be added to the WHERE part to restrict
        the foreign constraint check to specifically the ones referring
        to this field.

        This is to ensure this test class remains valid even with schema generation changes.
        """
        raise BadCodingException(
            "assert_field_exists only works if get_find_fk_constraint_name_condition is overridden."
        )

    def assert_field_exists(
        self,
        curs: Cursor[DictRow],
        table_name: str,
        field_name: str,
        postgres_type: str,
        table_fields: dict[str, dict[str, Any]] | None = None,
        is_identity: bool = False,
        is_nullable: bool = True,
        default: str | None = None,
        max_len: int | None = None,
        fk_to_table_name: str | None = None,
        enum_name: str | None = None,
    ) -> None:
        """
        Checks if the schema_data of a field exists.
        To reduce database calls, a table column data dict
        (as is returned by assert_table_fields)
        may optionally be input at the table_fields attribute.
        """
        field_data = AssertFieldData(
            table_name,
            field_name,
            postgres_type,
            table_fields,
            is_identity,
            is_nullable,
            default,
            max_len,
            fk_to_table_name,
            enum_name,
        )
        if table_fields:
            col_data = [table_fields[field_name]]
        else:
            col_data = curs.execute(
                f"SELECT * FROM information_schema.columns WHERE table_name='{table_name}' AND column_name='{field_name}';"
            ).fetchall()
        assert len(col_data) == 1
        self.assert_contained_in(
            {
                "table_catalog": "openslides",
                "table_name": table_name,
                "column_name": field_name,
                "data_type": "USER-DEFINED" if enum_name else postgres_type,
                "column_default": default,
                "is_nullable": "YES" if is_nullable else "NO",
                "is_updatable": "YES",
                "is_self_referencing": "NO",
                "is_identity": "YES" if is_identity else "NO",
                "identity_generation": "BY DEFAULT" if is_identity else None,
                "identity_start": "1" if is_identity else None,
                "identity_increment": "1" if is_identity else None,
                "identity_maximum": "2147483647" if is_identity else None,
                "identity_minimum": "1" if is_identity else None,
                "identity_cycle": "NO",
                "is_generated": "NEVER",
                "character_maximum_length": max_len,
            },
            col_data[0],
        )
        if enum_name:
            assert col_data[0]["udt_name"] == enum_name
        self.assert_constraint_existance(
            curs,
            table_name,
            exists=bool(fk_to_table_name),
            constraint_name_condition=self.get_find_fk_constraint_name_condition(
                field_data
            ),
            constraint_type="FOREIGN KEY",
        )

    def assert_constraint_existance(
        self,
        curs: Cursor[DictRow],
        table_name: str,
        constraint_name: str | None = None,
        exists: bool = True,
        constraint_type: str | None = None,
        constraint_name_condition: str | None = None,
    ) -> None:
        if not constraint_name_condition:
            if not constraint_name:
                raise BadCodingException(
                    "assert_constraint_existance needs a constraint_name"
                )
            constraint_name_condition = f"constraint_name='{constraint_name}'"
        if constraint_type:
            constraint_name_condition += f" AND constraint_type='{constraint_type}'"
        assert cast(
            dict[str, Any],
            curs.execute(
                f"SELECT COUNT(1) AS c FROM information_schema.table_constraints WHERE table_name='{table_name}' AND {constraint_name_condition};"
            ).fetchone(),
        )["c"] == (1 if exists else 0)

    def assert_view_exists(self, curs: Cursor[DictRow], view_name: str) -> None:
        assert (
            cast(
                dict[str, Any],
                curs.execute(
                    f"SELECT COUNT(1) FROM information_schema.views WHERE table_name='{view_name}';"
                ).fetchone(),
            )["count"]
            == 1
        )

    def assert_table_fields(
        self, curs: Cursor[DictRow], table_name: str, field_names: list[str]
    ) -> dict[str, dict[str, Any]]:
        cols = curs.execute(
            f"SELECT * FROM information_schema.columns WHERE table_name='{table_name}';"
        ).fetchall()
        colname_to_data = {col["column_name"]: col for col in cols}
        assert sorted(colname_to_data) == sorted(field_names)
        return colname_to_data

    def assert_trigger_exists(self, curs: Cursor[DictRow], trigger_name: str) -> None:
        assert self.get_trigger_exists(curs, trigger_name)

    def assert_trigger_not_exists(
        self, curs: Cursor[DictRow], trigger_name: str
    ) -> None:
        assert not self.get_trigger_exists(curs, trigger_name)

    def get_table_constraint_exists(
        self, curs: Cursor[DictRow], constraint_name: str
    ) -> bool:
        return cast(
            dict[str, Any],
            curs.execute(
                f"SELECT EXISTS(SELECT 1 FROM information_schema.table_constraints WHERE constraint_name = '{constraint_name}') AS exists;"
            ).fetchone(),
        )["exists"]

    def assert_table_constraint_exists(
        self, curs: Cursor[DictRow], constraint_name: str
    ) -> None:
        assert self.get_table_constraint_exists(curs, constraint_name)

    def assert_table_constraint_not_exists(
        self, curs: Cursor[DictRow], constraint_name: str
    ) -> None:
        assert not self.get_table_constraint_exists(curs, constraint_name)

    def get_index_exists(self, curs: Cursor[DictRow], index_name: str) -> bool:
        return cast(
            dict[str, Any],
            curs.execute(
                f"SELECT EXISTS(SELECT 1 FROM pg_indexes WHERE indexname = '{index_name}') AS exists;"
            ).fetchone(),
        )["exists"]

    def assert_index_exists(self, curs: Cursor[DictRow], index_name: str) -> None:
        assert self.get_index_exists(curs, index_name)

    def assert_index_not_exists(self, curs: Cursor[DictRow], index_name: str) -> None:
        assert not self.get_index_exists(curs, index_name)

    def assert_entries_count(
        self, cur: Cursor[DictRow], table_name: str, expected_count: int
    ) -> None:
        query = f"SELECT COUNT(*) FROM {table_name};"
        result = cur.execute(query).fetchone()
        if expected_count > 0:
            assert result, f"Database did not contain a result for this query.\n{query}"
        if result and (count := result["count"]) != expected_count:
            raise pytest.fail(
                f"Entries count mismatch for {table_name}. Expected: {expected_count}, received: {count}."
            )

    def assert_content_not_none(
        self,
        cur: Cursor[DictRow],
        query: str,
        value: dict[str, Any] | None = None,
        error_message: str = "",
    ) -> None:
        """
        Checks whether the first element of the result for `query` matches `value`.
        `value` should be None if the expected result is just not None.
        Because of this behavior, it can't be compared to an expected result of None.
        If a certain debug error message should be displayed provide error_message.
        """
        result = cur.execute(query).fetchone()
        if error_message:
            assert result, error_message
        else:
            assert result, f"Database did not contain a result for this query.\n{query}"
        if value is not None and result != value:
            raise pytest.fail(
                f"Database did not contain the expected result '{value} vs {result}' for this query.\n{query}"
            )

    def assert_entries_not_exist(self, view_name: str, filter_: Filter) -> None:
        """
        Checks whether there are no entries of the given collection that match the filter.
        """
        with get_new_os_conn() as conn:
            with conn.cursor() as curs:
                arguments: SqlArguments = []
                curs.execute(
                    sql.SQL("SELECT id FROM {view} WHERE {filter};").format(
                        view=sql.Identifier(view_name),
                        filter=BaseSqlQueryHelper.build_filter_str(
                            filter_, arguments, view_name
                        ),
                    ),
                    [arguments],
                )
                if entries_exist := curs.fetchall():
                    raise pytest.fail(
                        f"No {view_name} entries should match the filter: {filter_}.\n"
                        f"Found entries with ids: {[entry['id'] for entry in entries_exist]}\n"
                    )

    def get_migration_state(self) -> MigrationState | None:
        with get_new_os_conn() as conn:
            with conn.cursor() as curs:
                if result := curs.execute(
                    f"SELECT migration_state FROM version WHERE migration_index = {self.migration_number};"
                ).fetchone():
                    return result["migration_state"]
        return None

    def wait_for_migration_thread(self, for_seconds: int) -> None:
        """
        Waits for the thread to terminate and asserts the thread is not alive.
        """
        assert MigrationHelper.migrate_thread
        MigrationHelper.migrate_thread.join(for_seconds)
        assert not MigrationHelper.migrate_thread.is_alive()

    @staticmethod
    def transform_data(data: Any, field: Field | None = None) -> Any:
        """
        Purpose:
            Casts data so it is psycopg friendly in case it is not parsable by psycopg.
            Known and implemented cases:
                - Decimals
                - json (mostly Dictionaries)
                - Timestamps
        Input:
            - data: python formatted data
        Returns:
            - data: psycopg friendly data
        """
        if isinstance(field, DecimalField):
            data = Decimal(data)
        elif isinstance(field, TimestampField):
            data = datetime.fromtimestamp(data, ZoneInfo("UTC"))
        elif isinstance(field, JSONField):
            data = json_dumps(data)

        return data

    @staticmethod
    def table_and_id_from_table_fqid(table_fqid: str) -> tuple[str, int]:
        s = table_fqid.split("/")
        return s[0], int(s[1])

    def create_entries(
        self,
        data: dict[TableFullQualifiedId, PartialModel],
        intermediate_tables_data: dict[str, list[dict[str, Any]]] = {},
    ) -> None:
        assert data, "data can not be empty"
        with get_new_os_conn() as conn:
            with conn.cursor() as curs:
                for table_fqid, model_data in data.items():
                    assert model_data, "data can not contain empty dictionaries"
                    table_name, id_ = self.table_and_id_from_table_fqid(table_fqid)
                    model_data = {**model_data, "id": id_}
                    curs.execute(
                        sql.SQL(
                            "INSERT INTO {table_name} ({columns}) VALUES ({values});"
                        ).format(
                            table_name=sql.Identifier(table_name),
                            columns=sql.SQL(", ").join(
                                sql.Identifier(column) for column in model_data.keys()
                            ),
                            values=sql.SQL(", ").join(
                                sql.Placeholder() for _ in model_data
                            ),
                        ),
                        [*model_data.values()],
                        prepare=False,
                    )
                if intermediate_tables_data:
                    self.write_into_intermediate_table(curs, intermediate_tables_data)
                conn.commit()

    def assert_contained_in(
        self, is_dict: dict[str, Any], in_dict: dict[str, Any]
    ) -> None:
        check_dict = {key: in_dict.get(key) for key in is_dict}
        assert is_dict == check_dict

    def update_entries(
        self,
        tables_data: dict[TableFullQualifiedId, PartialModel],
        intermediate_tables_data: dict[str, list[dict[str, Any]]] = {},
    ) -> None:
        assert tables_data, "data can not be empty"
        with get_new_os_conn() as conn:
            with conn.cursor() as curs:
                for table_fqid, data in tables_data.items():
                    assert data, "data can not contain empty dictionaries"
                    table_name, id_ = self.table_and_id_from_table_fqid(table_fqid)
                    if len(data) == 1:
                        set_part = sql.SQL("{column} = {placeholder}").format(
                            column=sql.Identifier(list(data)[0]),
                            placeholder=sql.Placeholder(),
                        )
                    else:
                        set_part = sql.SQL("({columns}) = ({placeholders})").format(
                            columns=sql.SQL(", ").join(
                                sql.Identifier(column) for column in data
                            ),
                            placeholders=sql.SQL(", ").join(
                                sql.Placeholder() for _ in data
                            ),
                        )
                    curs.execute(
                        sql.SQL(
                            "UPDATE {table_name} SET {set_part} WHERE id = {id};"
                        ).format(
                            table_name=sql.Identifier(table_name),
                            set_part=set_part,
                            id=sql.Placeholder(),
                        ),
                        [*data.values(), id_],
                        prepare=False,
                    )
                if intermediate_tables_data:
                    self.write_into_intermediate_table(curs, intermediate_tables_data)
                conn.commit()

    @staticmethod
    def write_into_intermediate_table(
        curs: Cursor[DictRow],
        intermediate_tables_data: dict[str, list[dict[str, Any]]],
    ) -> None:
        for table_name, data in intermediate_tables_data.items():
            column_names = data[0].keys()
            if not all(item.keys() == column_names for item in data[1:]):
                raise BadCodingException("All the keys in 'data' must be the same.")
            curs.execute(
                sql.SQL("INSERT INTO {table} ({columns}) VALUES {values};").format(
                    table=sql.Identifier(table_name),
                    columns=sql.SQL(", ").join(
                        sql.Identifier(column) for column in column_names
                    ),
                    values=sql.SQL(", ").join(
                        sql.SQL("({values_placeholders})").format(
                            values_placeholders=sql.SQL(", ").join(
                                sql.Placeholder() for _ in column_names
                            )
                        )
                        for _ in data
                    ),
                ),
                [
                    target_value
                    for data_item in data
                    for target_value in data_item.values()
                ],
                prepare=False,
            )

    def check_entries(
        self,
        expected_data: ModelMap,
        enum_list_columns: dict[Collection, list[str]] = {},
    ) -> None:
        assert expected_data, "data can not be empty"
        failing_rows: dict[TableFullQualifiedId, list[tuple[str, Any, Any]]] = {}
        missing_rows: dict[Collection, list[Id]] = defaultdict(list)

        with get_new_os_conn() as conn:
            with conn.cursor() as curs:
                for collection, expected_models in expected_data.items():
                    if not expected_models or not all(
                        data for data in expected_models.values()
                    ):
                        raise BadCodingException(
                            "expected_data can not contain empty dictionaries"
                        )

                    # Collect all the column names per collection, cast text[] for enum[]
                    columns = [
                        (
                            sql.SQL("{}::text[] AS {}").format(
                                sql.Identifier(column),
                                sql.Identifier(column),
                            )
                            if column in enum_list_columns.get(collection, [])
                            else sql.Identifier(column)
                        )
                        for column in {
                            "id",
                            *(
                                column
                                for model in expected_models.values()
                                for column in model
                            ),
                        }
                    ]
                    curs.execute(
                        sql.SQL(
                            "SELECT {columns} FROM {view} WHERE id = ANY({ids});"
                        ).format(
                            columns=sql.SQL(", ").join(columns),
                            view=sql.Identifier(collection),
                            ids=sql.Placeholder(),
                        ),
                        [list(expected_models)],
                    )

                    rows = {row["id"]: row for row in curs.fetchall()}
                    for id_, expected_model in expected_models.items():
                        if id_ not in rows:
                            missing_rows[collection].append(id_)
                        elif mismatch := [
                            (column, database_value, expected_value)
                            for column, expected_value in expected_model.items()
                            if (database_value := rows[id_][column]) != expected_value
                        ]:
                            failing_rows[
                                fqid_from_collection_and_id(collection, id_)
                            ] = mismatch

        if not missing_rows and not failing_rows:
            return
        errors = []
        if missing_rows:
            errors.append("Rows don't exist:")
            for collection, ids in missing_rows.items():
                errors.append(f"\t{collection}: {ids}")
        if failing_rows:
            errors.append("Rows differ in column(s):")
            for fqid, diff in failing_rows.items():
                errors.append(f"\t{fqid}:")
                for column, actual, expected in diff:
                    errors.append(f"\t\t{column}: {actual} (expected: {expected})")
        raise pytest.fail("\n".join(errors))
