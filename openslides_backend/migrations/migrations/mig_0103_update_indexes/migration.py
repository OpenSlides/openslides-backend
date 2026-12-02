from collections import defaultdict
from typing import Any

from psycopg import Cursor
from psycopg.rows import DictRow

from meta.dev.src.generate_sql_schema import Helper
from meta.dev.src.helper_get_names import (
    FieldSqlErrorType,
    HelperGetNames,
    InternalHelper,
    TableFieldType,
)
from openslides_backend.migrations.base import BaseMigration

# from .indexes import schema_indexes


class Migration(BaseMigration):
    """
    Mitigates the effects of the initial implementation of Migration 100
    by dropping indexes and unique constraints not present in the schema
    and creating new ones with the correct names.
    Removes duplicated indexes according to new schema changes.
    Makes unique constraints deferrable.
    """

    ORIGIN_COLLECTIONS = [
        "action_worker",
        "agenda_item",
        "assignment",
        "assignment_candidate",
        "chat_group",
        "chat_message",
        "committee",
        "gender",
        "group",
        "history_entry",
        "history_position",
        "import_preview",
        "list_of_speakers",
        "mediafile",
        "meeting",
        "meeting_mediafile",
        "meeting_user",
        "motion",
        "motion_block",
        "motion_category",
        "motion_change_recommendation",
        "motion_comment",
        "motion_comment_section",
        "motion_editor",
        "motion_state",
        "motion_submitter",
        "motion_supporter",
        "motion_workflow",
        "motion_working_group_speaker",
        "option",
        "organization",
        "organization_tag",
        "personal_note",
        "point_of_order_category",
        "poll",
        "poll_candidate",
        "poll_candidate_list",
        "projection",
        "projector",
        "projector_countdown",
        "projector_message",
        "speaker",
        "structure_level",
        "structure_level_list_of_speakers",
        "tag",
        "theme",
        "topic",
        "user",
        "vote",
    ]

    @staticmethod
    def data_definition(curs: Cursor[DictRow]) -> None:
        # Fetch indexes from the database
        curs.execute(
            """
            SELECT
                i.tablename,
                jsonb_object_agg(i.indexname, c.contype) AS indexnames
            FROM pg_indexes i
            LEFT JOIN pg_constraint c
            ON c.conname = i.indexname
            WHERE (
                i.schemaname = 'public'
                AND (
                    i.tablename LIKE 'nm_%%'
                    OR i.tablename LIKE 'gm_%%'
                    OR (i.tablename = ANY(%s) AND c.contype IS DISTINCT FROM 'p')
                )
            )
            GROUP BY i.tablename;
        """,
            [[f"{collection}_t" for collection in Migration.ORIGIN_COLLECTIONS]],
        )
        database_indexes = {
            row["tablename"]: row["indexnames"] for row in curs.fetchall()
        }
        # Calculate indexes defined in schema
        schema_indexes: dict[str, dict[str, dict[str, Any]]] = defaultdict(dict)
        for collection, collection_data in InternalHelper.MODELS.items():
            if collection == "_meta":
                continue
            table_name = HelperGetNames.get_table_name(collection)
            for unique_together_key in ["unique_together", "unique_together_strict"]:
                if fields_groups := collection_data.get(unique_together_key):
                    for fields in fields_groups:
                        constraint_name = HelperGetNames.get_unique_constraint_name(
                            collection, Helper.split_unique_together_fields(fields)
                        )
                        schema_indexes[table_name][constraint_name] = {
                            "contype": "u",
                            "fields": fields,
                            "strict": "strict" in unique_together_key,
                        }
            for field_name, field_def in collection_data["fields"].items():
                if field_name == "id":
                    continue
                if "relation" in (type_ := field_def["type"]):
                    own_table_field = TableFieldType(collection, field_name, field_def)
                    if "generic" not in type_:
                        foreign_table_field: TableFieldType = (
                            TableFieldType.get_definitions_from_foreign(
                                field_def.get("to"), field_def.get("reference")
                            )
                        )
                        state, primary, _, _ = (
                            InternalHelper.check_relation_definitions(
                                own_table_field, [foreign_table_field]
                            )
                        )
                        if type_ == "relation":
                            if (
                                foreign_table_field.field_def["type"] == "relation"
                                and state == FieldSqlErrorType.FIELD
                            ):
                                constraint_name = (
                                    HelperGetNames.get_unique_constraint_name(
                                        collection, [field_name]
                                    )
                                )
                                schema_indexes[table_name][constraint_name] = {
                                    "contype": "u",
                                    "fields": field_name,
                                }
                            elif (
                                foreign_table_field.field_def["type"] == "relation-list"
                            ):
                                schema_indexes[table_name][
                                    HelperGetNames.get_index_name(
                                        table_name, field_name
                                    )
                                ] = {
                                    "contype": None,
                                    "field": field_name,
                                }
                        elif (
                            "sql" not in field_def
                            and foreign_table_field.field_def["type"] == "relation-list"
                            and primary
                            and state != FieldSqlErrorType.ERROR
                        ):
                            nm_table_name, field1, field2 = (
                                Helper.get_nm_table_name_and_fields(
                                    own_table_field, foreign_table_field
                                )
                            )
                            nm_table_name = HelperGetNames.get_table_name(nm_table_name)
                            schema_indexes[nm_table_name] = {
                                HelperGetNames.get_nm_pk_constraint_name(
                                    nm_table_name
                                ): {
                                    "contype": "p",
                                    "fields": f"{field1}, {field2}",
                                },
                                HelperGetNames.get_index_name(nm_table_name, field1): {
                                    "contype": None,
                                    "field": field1,
                                },
                                HelperGetNames.get_index_name(nm_table_name, field2): {
                                    "contype": None,
                                    "field": field2,
                                },
                            }
                    else:
                        foreign_table_fields: list[TableFieldType] = (
                            InternalHelper.get_definitions_from_foreign_list(
                                field_def.get("to"), field_def.get("reference")
                            )
                        )
                        if type_ == "generic-relation-list":
                            (
                                gm_table_name,
                                own_table_name_with_ref_column,
                                intermediate_field_to_foreign_table_field,
                                own_table_name,
                                own_table_column,
                                foreign_table_ref_lines,
                                indices_lines,
                            ) = Helper.get_gm_table_config(
                                own_table_field, foreign_table_fields
                            )
                            index_1 = HelperGetNames.get_index_name(
                                gm_table_name, own_table_name_with_ref_column
                            )
                            index_2 = HelperGetNames.get_index_name(
                                gm_table_name, own_table_column
                            )
                            unique_constraint_name = (
                                HelperGetNames.get_generic_unique_constraint_name(
                                    own_table_name_with_ref_column, own_table_column
                                )
                            )
                            schema_indexes[gm_table_name] = {
                                unique_constraint_name: {
                                    "contype": "u",
                                    "fields": f"{own_table_name_with_ref_column}, {own_table_column}",
                                },
                                index_1: {
                                    "contype": None,
                                    "field": own_table_name_with_ref_column,
                                },
                                index_2: {
                                    "contype": None,
                                    "field": own_table_column,
                                },
                            }
                            for foreign_table_field in foreign_table_fields:
                                gm_content_field = HelperGetNames.get_gm_content_field(
                                    own_table_column, foreign_table_field.table
                                )
                                schema_indexes[gm_table_name][
                                    HelperGetNames.get_index_name(
                                        gm_table_name, gm_content_field
                                    )
                                ] = {"contype": None, "field": gm_content_field}
                        else:
                            for foreign_table_field in foreign_table_fields:
                                generic_plain_field_name = (
                                    HelperGetNames.get_generic_plain_field_name(
                                        own_table_field.column,
                                        foreign_table_field.table,
                                        foreign_table_field.ref_column,
                                    )
                                )
                                if foreign_table_field.field_def["type"] == "relation":
                                    schema_indexes[table_name][
                                        HelperGetNames.get_unique_constraint_name(
                                            collection, [generic_plain_field_name]
                                        )
                                    ] = {
                                        "contype": "u",
                                        "fields": generic_plain_field_name,
                                    }
                                else:
                                    schema_indexes[table_name][
                                        HelperGetNames.get_index_name(
                                            table_name, generic_plain_field_name
                                        )
                                    ] = {
                                        "contype": None,
                                        "field": generic_plain_field_name,
                                    }
                else:
                    if field_def.get("unique", False):
                        schema_indexes[table_name][
                            HelperGetNames.get_unique_constraint_name(
                                collection, [field_name]
                            )
                        ] = {"contype": "u", "fields": field_name}
                    if sequence_scope := field_def.get("sequence_scope"):
                        schema_indexes[table_name][
                            HelperGetNames.get_unique_constraint_name(
                                collection, [field_name, sequence_scope]
                            )
                        ] = {
                            "contype": "u",
                            "fields": f"{field_name}, {sequence_scope}",
                        }
        with open(
            "openslides_backend/migrations/migrations/mig_0103_update_indexes/indexes.py",
            "w",
        ) as dest:
            dest.write(str(dict(schema_indexes)))

        # Calculate diff
        drop: dict[str, dict[str, str]] = defaultdict(dict)
        create: dict[str, dict[str, dict[str, Any]]] = defaultdict(dict)
        for table_name, indexes in schema_indexes.items():
            if table_name not in database_indexes:
                create[table_name] = indexes
            else:
                if missing := {
                    i: i_def
                    for i, i_def in indexes.items()
                    if i_def["contype"] == "u"
                    or i not in database_indexes.get(table_name, {})
                }:
                    create[table_name] = missing
                if extra := {
                    i: contype
                    for i, contype in database_indexes.get(table_name, {}).items()
                    if contype == "u" or i not in indexes
                }:
                    drop[table_name] = extra
        for table_name in set(database_indexes) - set(schema_indexes):
            drop[table_name] = database_indexes[table_name]

        # Process diff
        for table_name, drop_indexes in drop.items():
            for name, contype in drop_indexes.items():
                if contype in ["u", "p"]:
                    curs.execute(f"ALTER TABLE {table_name} DROP CONSTRAINT {name};")
                else:
                    curs.execute(f"DROP INDEX {name};")
        for table_name, create_indexes in create.items():
            for name, attributes in create_indexes.items():
                if attributes["contype"] == "u":
                    strict = " NULLS NOT DISTINCT" if attributes.get("strict") else ""
                    deferrable = "" if table_name.startswith("gm_") else " DEFERRABLE"
                    curs.execute(
                        f"ALTER TABLE {table_name} ADD CONSTRAINT {name} UNIQUE{strict} ({attributes['fields']}){deferrable};"
                    )
                elif attributes["contype"] == "p":
                    curs.execute(
                        f"ALTER TABLE {table_name} ADD CONSTRAINT {name} PRIMARY KEY ({attributes['fields']});"
                    )
                else:
                    curs.execute(
                        f"CREATE INDEX {name} ON {table_name} ({attributes['field']});"
                    )
