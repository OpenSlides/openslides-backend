import threading
from collections import defaultdict
from typing import Any

from psycopg import Connection, adapt, rows, sql
from psycopg.errors import (
    CheckViolation,
    DatabaseError,
    DatatypeMismatch,
    DeadlockDetected,
    GeneratedAlways,
    InFailedSqlTransaction,
    InterfaceError,
    NotNullViolation,
    ProgrammingError,
    SerializationFailure,
    StringDataRightTruncation,
    SyntaxError,
    UndefinedColumn,
    UndefinedTable,
    UniqueViolation,
)

from openslides_backend.models.base import model_registry
from openslides_backend.models.fields import (
    CharField,
    Field,
    GenericRelationListField,
    RelationListField,
)
from openslides_backend.services.postgresql.db_connection_handling import (
    retry_on_db_failure,
)
from openslides_backend.shared.exceptions import (
    BadCodingException,
    DatabaseException,
    DatabaseInternalException,
    InvalidData,
    InvalidFormat,
    ModelDoesNotExist,
    ModelExists,
)
from openslides_backend.shared.interfaces.event import (
    Event,
    EventType,
    ListField,
    ListFieldsDict,
)
from openslides_backend.shared.interfaces.write_request import WriteRequest
from openslides_backend.shared.otel import make_span
from openslides_backend.shared.patterns import (
    Collection,
    FullQualifiedId,
    Id,
    collection_and_id_from_fqid,
    fqid_from_collection_and_id,
)
from openslides_backend.shared.typing import JSON, PartialModel

from ...shared.interfaces.env import Env
from ...shared.interfaces.logging import LoggingModule
from .database_reader import DatabaseReader
from .event_types import EVENT_TYPE
from .query_helper import SqlQueryHelper

EventData = tuple[FullQualifiedId, EVENT_TYPE, JSON, int]


class DatabaseWriter(SqlQueryHelper):
    _lock = threading.Lock()
    database_reader: DatabaseReader
    env: Env

    def __init__(
        self, connection: Connection[rows.DictRow], logging: LoggingModule, env: Env
    ) -> None:
        self.env = env
        self.logger = logging.getLogger(__name__)
        self.connection = connection
        self.database_reader = DatabaseReader(self.connection, logging, env)

    @retry_on_db_failure
    def write(
        self,
        write_requests: list[WriteRequest],
    ) -> dict[FullQualifiedId, dict[str, Any]]:
        self.write_requests = write_requests

        modified_models: dict[FullQualifiedId, dict[str, Any]] = defaultdict(dict)
        with self._lock:
            for write_request in self.write_requests:
                with make_span(self.env, "write with database context"):

                    results = self.write_events(
                        write_request.events, write_request.defer_constraints
                    )
                    for fqid, model in results.items():
                        modified_models[fqid].update(model)

        return modified_models

    def get_request_name(self, event: WriteRequest) -> str:
        return type(event).__name__.replace("Request", "").replace("Event", "").upper()

    def write_events(
        self, events: list[Event], defer_constraints: list[str] | None
    ) -> dict[FullQualifiedId, dict[str, Any]]:
        if not events:
            raise BadCodingException("Events are needed.")

        models_created_or_updated: dict[FullQualifiedId, dict[str, Any]] = defaultdict(
            dict
        )
        for event in events:
            if fqid := event.get("fqid"):
                collection, id_ = collection_and_id_from_fqid(fqid)

                # fqid and event_payload.id must match
                if (
                    event["type"] != EventType.Delete
                    and (fields := event.get("fields"))
                    and (event_id := fields.get("id"))
                    and id_ != event_id
                ):
                    raise BadCodingException(
                        f"Fqid '{fqid}' and id '{event_id}' are mismatching."
                    )
            else:
                collection = event["collection"]
                id_ = None

            match event["type"]:
                case EventType.Create:
                    fqid, data = self.insert_model(event, collection, id_)
                    models_created_or_updated[fqid] = data
                case EventType.Update:
                    assert id_
                    fqid, data = self.update_model(
                        event, collection, id_, defer_constraints
                    )
                    models_created_or_updated[fqid].update(data)
                case EventType.Delete:
                    assert id_
                    models_created_or_updated[
                        self.delete_model(event, collection, id_)
                    ] = {}

        return models_created_or_updated

    def insert_model(
        self, event: Event, collection: Collection, id_: Id | None
    ) -> tuple[FullQualifiedId, dict[str, Any]]:
        event_fields = event.get("fields", dict())
        event_return_fields = event.get("return_fields", ["id"])
        if "id" not in event_return_fields:
            event_return_fields.append("id")
        simple_fields, intermediate_tables = self.get_simple_fields_intermediate_table(
            event_fields, collection
        )
        if id_ and not simple_fields.get("id"):
            simple_fields["id"] = id_
        statement = sql.SQL("""
            INSERT INTO {table_name} ({columns})
            VALUES ({values})
            """).format(
            table_name=sql.Identifier(f"{collection}_t"),
            columns=sql.SQL(", ").join(map(sql.Identifier, simple_fields)),
            values=sql.SQL(", ").join(sql.SQL("%s") for _ in range(len(simple_fields))),
        )
        result = self.execute_sql(
            statement,
            list(simple_fields.values()),
            collection,
            id_,
            return_fields=event_return_fields,
        )
        id_ = result.get("id", 0)
        self.write_to_intermediate_tables(
            event_fields, intermediate_tables, id_, collection
        )
        return fqid_from_collection_and_id(collection, id_), result

    def delete_model(
        self, event: Event, collection: Collection, id_: Id
    ) -> FullQualifiedId:
        statement = sql.SQL("""
            DELETE FROM {table_name} WHERE id = {id}
            """).format(
            id=sql.Literal(id_), table_name=sql.Identifier(f"{collection}_t")
        )
        return fqid_from_collection_and_id(
            collection, self.execute_sql(statement, [], collection, id_).get("id", 0)
        )

    def update_model(
        self,
        event: Event,
        collection: Collection,
        id_: Id,
        defer_constraints: list[str] | None = None,
    ) -> tuple[FullQualifiedId, dict[str, Any]]:
        table = sql.Identifier(f"{collection}_t")
        statement = sql.SQL("""
            UPDATE {table} AS {row} SET
            """).format(
            table=table,
            row=sql.Identifier(f"{collection}_row"),
        )

        event_fields = event["fields"]
        event_return_fields = event.get("return_fields", ["id"])
        set_fields_dict, intermediate_tables = (
            self.get_simple_fields_intermediate_table(event_fields, collection)
        )

        self.delete_from_intermediate_tables(
            event_fields, intermediate_tables, id_, collection, directly=False
        )
        self.write_to_intermediate_tables(
            event_fields, intermediate_tables, id_, collection
        )

        list_fields = event.get("list_fields") or dict()
        add_dict = list_fields.get("add", dict())
        remove_dict = list_fields.get("remove", dict())
        array_types, nm_relation_list_fields = (
            self.get_array_types_and_nm_relation_list_fields(
                collection, add_dict, remove_dict
            )
        )

        for field_name in nm_relation_list_fields:
            if field_name in add_dict:
                self.write_to_intermediate_tables(
                    add_dict, nm_relation_list_fields, id_, collection
                )
            if field_name in remove_dict:
                self.delete_from_intermediate_tables(
                    remove_dict, nm_relation_list_fields, id_, collection, directly=True
                )

        array_statements_per_field, array_values = self.get_array_values(
            collection, table, set_fields_dict, add_dict, remove_dict, array_types
        )

        statement += sql.SQL(", ").join(
            sql.SQL("""{field} = %s""").format(
                field=sql.Identifier(field_name),
            )
            for field_name in set_fields_dict.keys()
            if field_name not in array_statements_per_field
        )
        arguments = [
            value
            for field_name, value in set_fields_dict.items()
            if field_name not in array_statements_per_field
        ]

        if array_statements_per_field and any(
            k for k in set_fields_dict if k not in array_statements_per_field
        ):
            statement += sql.SQL(", ")
        statement += sql.SQL(", ").join(
            sql.SQL("""
            {field} = {array_statement}""").format(
                field=sql.Identifier(field),
                array_statement=statement,
            )
            for field, statement in array_statements_per_field.items()
        )
        for array_value in array_values:
            arguments.extend(array_value)

        # to prevent missing exceptions and a malformed statement we construct a noop
        if not arguments:
            return fqid_from_collection_and_id(collection, id_), {}

        statement += sql.SQL("""
            WHERE id = {id}
            """).format(id=id_)
        return fqid_from_collection_and_id(
            collection,
            id_,
        ), self.execute_sql(
            statement,
            arguments,
            collection,
            id_,
            return_fields=event_return_fields,
            defer_constraints=defer_constraints,
        )

    def is_primary_nm_relation(self, field: Field) -> bool:
        return bool(
            field.is_primary
            and field.write_fields
            and isinstance(field, (RelationListField, GenericRelationListField))
        )

    def get_simple_fields_intermediate_table(
        self, event_fields: PartialModel, collection: Collection
    ) -> tuple[dict[str, Any], dict[str, Field]]:
        """
        returns in the tuple
            * a dict of the fields that do not need special handling within an intermediate table.
            * a dict of the other fields with their field representation from the model_registry.
        """
        collection_cls = model_registry[collection]()
        return {
            field_name: value
            for field_name, value in event_fields.items()
            if (field := collection_cls.get_field(field_name))
            if not field.is_view_field
            if not field_name == "organization_id"
        }, {
            field_name: field
            for field_name in event_fields
            if (field := collection_cls.get_field(field_name))
            if self.is_primary_nm_relation(field)
        }

    def get_array_types_and_nm_relation_list_fields(
        self,
        collection: Collection,
        add_dict: ListFieldsDict,
        remove_dict: ListFieldsDict,
    ) -> tuple[dict[str, sql.Composable], dict[str, Field]]:
        """
        used for 'add' and 'remove' list fields
        returns in the tuple
            * a dict of all fields that are just list fields with the field list type
            * a dict of all fields that are relation fields
        """
        collection_cls = model_registry[collection]()
        array_type_dict = dict()
        nm_relation_list_fields = dict()
        for dictionary in [add_dict, remove_dict]:
            for field_name, value_list in dictionary.items():
                if field := collection_cls.get_field(field_name):
                    if value_list and not field.is_view_field:
                        array_type_dict[field_name] = self.get_array_type(
                            collection, field_name, type(value_list[0])
                        )
                    if self.is_primary_nm_relation(field):
                        nm_relation_list_fields[field_name] = field
        return (array_type_dict, nm_relation_list_fields)

    def write_to_intermediate_tables(
        self,
        event_fields: PartialModel,
        intermediate_tables: dict[str, Field],
        id_: Id,
        collection: Collection,
    ) -> None:
        """writes a row to the intermediate table with the own id and the relationfield from the event."""
        for field_name, field in intermediate_tables.items():
            if not field.write_fields:
                raise BadCodingException(
                    f"The field {field_name} should be in an n:m relation and thus have the corresponding table information."
                )
            intermediate_table, close_side, far_side, _ = field.write_fields
            if values := event_fields.get(field_name):
                statement = sql.SQL("""
                    INSERT INTO {table_name} ({columns})
                    VALUES {placeholders}
                    ON CONFLICT ({columns}) DO NOTHING
                    """).format(
                    table_name=sql.Identifier(intermediate_table),
                    columns=sql.Identifier(close_side)
                    + sql.SQL(", ")
                    + sql.Identifier(far_side),
                    placeholders=sql.SQL(", ").join(
                        sql.SQL(f"(%(own_id)s, %({nr})s)") for nr in range(len(values))
                    ),
                )
                self.execute_sql(
                    statement,
                    {
                        **{str(nmbr): val for nmbr, val in enumerate(values)},
                        "own_id": id_,
                    },
                    collection,
                    id_,
                    return_fields=None,
                )

    def delete_from_intermediate_tables(
        self,
        event_fields: PartialModel,
        intermediate_tables: dict[str, Field],
        id_: Id,
        collection: Collection,
        directly: bool,
    ) -> None:
        """
        Deletes all rows with the combination of the given id_ and the list from the intermediate tables.
        If directly is True, the values of the list are used. Otherwise the negation of those is used.
        """
        for field_name, field in intermediate_tables.items():
            if not field.write_fields:
                raise BadCodingException(
                    f"The field {field_name} should be in an n:m relation and thus have the corresponding table information."
                )
            if not (other_column_values := event_fields.get(field_name)):
                if directly:
                    continue
                else:
                    other_column_values = []
            elif not isinstance(other_column_values, list):
                other_column_values = [other_column_values]
            intermediate_table, own_column, other_column, *_ = field.write_fields
            statement = sql.SQL("""
                DELETE FROM {table_name}
                WHERE ({own_column} = {id} AND {negation}({other_column} = ANY(%s)))
                """).format(
                table_name=sql.Identifier(intermediate_table),
                own_column=sql.Identifier(own_column),
                other_column=sql.Identifier(other_column),
                negation=sql.SQL("") if directly else sql.SQL("NOT "),
                id=id_,
            )
            self.execute_sql(
                statement, [other_column_values], collection, id_, return_fields=None
            )

    def get_array_values(
        self,
        collection: Collection,
        table: sql.Identifier,
        set_dict: PartialModel,
        add_dict: ListFieldsDict,
        remove_dict: ListFieldsDict,
        field_array_types: dict[str, sql.Composable],
    ) -> tuple[
        dict[str, sql.Composed],
        list[tuple[ListField, ListField, ListField] | tuple[ListField, ListField]],
    ]:
        """
        returns the composed array calculation strings and the lists/arrays to be inserted as arguments
        """
        return (
            {
                field_name: sql.SQL("""ARRAY(
                SELECT unnest({col_or_placeholder_plus_type}) AS list_element{nothing_or_table}
                EXCEPT
                SELECT unnest(%s{remove_list_type})
                UNION
                SELECT unnest(%s{add_list_type})
                ORDER BY list_element
            )""").format(
                    col_or_placeholder_plus_type=(
                        sql.Placeholder() + array_type
                        if field_name in set_dict
                        else sql.Identifier(f"{collection}_row", field_name)
                    ),
                    nothing_or_table=(
                        sql.SQL("")
                        if field_name in set_dict
                        else sql.SQL(" FROM ") + table
                    ),
                    add_list_type=array_type,
                    remove_list_type=array_type,
                )
                for field_name, array_type in field_array_types.items()
            },
            [
                (
                    (
                        set_dict[field_name],
                        remove_dict.get(field_name, []),
                        add_dict.get(field_name, []),
                    )
                    if field_name in set_dict
                    else (
                        remove_dict.get(field_name, []),
                        add_dict.get(field_name, []),
                    )
                )
                for field_name in field_array_types.keys()
            ],
        )

    def execute_sql(
        self,
        statement: sql.Composed,
        arguments: list[Any] | dict[str, Any],
        collection: Collection,
        target_id: Id | None,
        return_fields: list[str] | None = ["id"],
        defer_constraints: list[str] | None = None,
    ) -> dict[str, Any]:
        """
        Used for write events; except for those parts writing on intermediate tables.
        Executes the statement with the arguments.
        Returns the id if return_id is True else returns zero.
        """
        if return_fields:
            statement += sql.SQL("""RETURNING {fields};""").format(
                fields=sql.SQL(", ").join(sql.SQL(field) for field in return_fields)
            )
        error_fqid = fqid_from_collection_and_id(collection, target_id or 0)
        try:
            with self.connection.cursor() as curs:
                if defer_constraints:
                    for constraint in defer_constraints:
                        curs.execute(f"SET CONSTRAINTS {constraint} DEFERRED;")
                curs.execute(statement, arguments)
                if return_fields:
                    result = curs.fetchone()
                    if not result or curs.statusmessage in ["DELETE 0", "UPDATE 0"]:
                        assert target_id  # we will never reach here with delete or update events being None on id
                        raise ModelDoesNotExist(error_fqid)
                    return result
        except DatabaseException as e:
            raise e
        except InFailedSqlTransaction as e:
            self.logger.error(str(e))
            raise BadCodingException(
                f"Tried to set {error_fqid} in an already broken transaction."
            ) from e
        except UniqueViolation as e:
            self.logger.error(str(e))
            if "duplicate key value violates unique constraint" in e.args[0]:
                if "Key (id)" in e.args[0]:
                    raise ModelExists(error_fqid) from e
                elif "," not in e.args[0]:
                    model = model_registry[collection]
                    key = e.args[0].split(")=")[0].split("(")[1]
                    value = e.args[0].split("=(")[1].split(")")[0]
                    field = model.try_get_field(key)
                    value = f"'{value}'" if type(field) is CharField else value
                    raise InvalidData(
                        f"{error_fqid}: {model_registry[collection].verbose_name.capitalize()} with {key} {value} already exists."
                    ) from e
            raise InvalidData(f"{error_fqid}: {e.args[0].split('\n')[0]}") from e
        except NotNullViolation as e:
            self.logger.error(str(e))
            column = e.args[0].split('"')[1]
            raise BadCodingException(
                f"Missing fields '{column}' in '{error_fqid}'. Ooopsy Daisy! {e}"
            ) from e
        except GeneratedAlways as e:
            self.logger.error(str(e))
            raise BadCodingException(
                "Used a field that must only be generated by the database."
            ) from e
        except UndefinedColumn as e:
            self.logger.error(str(e))
            column = e.args[0].split('"')[1]
            raise InvalidFormat(
                f"Field '{column}' does not exist in collection '{collection}'."
            ) from e
        except UndefinedTable as e:
            self.logger.error(str(e))
            table = e.args[0].split('"')[1]
            if table.startswith(("gm_", "nm_")):
                raise InvalidFormat(
                    f"Intermediate table '{table}' does not exist for collection: '{collection}'."
                ) from e
            else:
                raise InvalidFormat(
                    f"Collection '{collection}' does not exist in the database."
                ) from e
        except DatatypeMismatch as e:
            self.logger.error(str(e))
            column = e.args[0].split('"')[1]
            raise InvalidFormat(
                f"Invalid data type for '{column}' in {error_fqid}. {e}"
            ) from e
        except CheckViolation as e:
            self.logger.error(str(e))
            _, table, _, constraint_name, *_ = e.args[0].split('"')
            # Fetch the generated constraint from the initially applied schema.
            in_table_block = False
            constraint = ""
            with open("meta/dev/sql/schema_relational.sql") as f:
                for line in f:
                    # search only in the table block to prevent finding duplicates of other tables
                    if "CREATE TABLE" in line and f" {table} " in line:
                        in_table_block = True
                    elif in_table_block and f"CONSTRAINT {constraint_name} " in line:
                        constraint = line
                        break
                    elif line == "":
                        break
            # Using psycopgs inner working for a conversion into the real SQL.
            with self.connection.cursor() as curs:
                curs._tx = adapt.Transformer(curs)
                real_statement = curs._convert_query(statement, arguments)
            fields = (
                statement.as_string().split("(")[1].split(")")[0]
                if "UPDATE " not in statement.as_string()
                else statement.as_string().split("SET\n")[1].split("WHERE\n")[0].strip()
            )
            raise InvalidFormat(
                f"""{e.args[0] if self.env.is_dev_mode() else ""}
        Violating data formatting or other constraints for fqid '{fqid_from_collection_and_id(collection, target_id or 0)}'
        {"The psycopg arguments are: " + str(arguments) if self.env.is_dev_mode() else ""}
        The fields are: {fields}
        The constraint from the relational schema:
        {constraint}        The postgres statement: {real_statement.query.decode()}"""
            ) from e
        except ProgrammingError as e:
            self.logger.error(str(e))
            if "Constant value constraint violated for " in e.args[0]:
                raise InvalidFormat(e.args[0]) from e
            raise InvalidFormat(f"Invalid data for '{error_fqid}'.") from e
        except StringDataRightTruncation as e:
            self.logger.error(str(e))
            raise InvalidData(
                f"Invalid data passed in '{error_fqid}':\n\n{statement} \n\n{arguments} \n\n{e.args}"
            ) from e
        except SyntaxError as e:
            self.logger.error(str(e))
            if 'syntax error at or near "WHERE"' in e.args[0]:
                raise ModelDoesNotExist(
                    fqid_from_collection_and_id(collection, target_id or 0)
                ) from e
            else:
                raise e
        except DeadlockDetected as e:
            self.logger.error(str(e))
            raise DatabaseInternalException(f"{e}") from e
        except SerializationFailure as e:
            self.logger.error(str(e))
            raise DatabaseInternalException("SerializationFailure") from e
        except DatabaseError as e:
            self.logger.error(str(e))
            raise DatabaseException("Psycopg encountered a new problem.") from e
        except InterfaceError as e:
            self.logger.error(str(e))
            raise DatabaseException(
                "The user encountered a new problem with psycopg."
            ) from e
        except Exception as e:
            self.logger.error(str(e))
            raise DatabaseException("Unexpected error writing to database.") from e
            # raise ModelLocked(f"Model ... is locked on fields .... {e}\
            #     This is not the end. There will be more next episode. To be continued.")

        return {}

    @retry_on_db_failure
    def reserve_ids(self, collection: str, amount: int) -> list[Id]:
        with make_span(self.env, "reserve ids"):
            with self.connection.cursor() as curs:
                statement = sql.SQL(
                    """SELECT nextval('{collection}_t_id_seq') FROM generate_series(1, {amount})"""
                ).format(
                    collection=sql.SQL(collection),
                    amount=sql.Literal(amount),
                )
                if result := curs.execute(statement).fetchall():
                    ids = [item.get("nextval", 0) for item in result]
                else:
                    raise BadCodingException("db id sequence broken.")
                self.logger.debug(f"{len(ids)} ids reserved")
                return ids

    @retry_on_db_failure
    def truncate_db(self) -> None:
        with self.connection.cursor() as curs:
            curs.execute("SELECT tablename from pg_tables WHERE schemaname = 'public'")
            table_names = ", ".join(table["tablename"] for table in curs.fetchall())
        self.connection.execute(f"TRUNCATE TABLE {table_names} RESTART IDENTITY;")
