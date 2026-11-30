from collections import defaultdict
from typing import Any

from psycopg import Cursor
from psycopg.rows import DictRow

from meta.dev.src.alter_schema_helper import AlterSchemaHelper
from meta.dev.src.helper_get_names import HelperGetNames
from openslides_backend.migrations.base import BaseMigration

from .indexes import schema_indexes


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
            [
                [
                    HelperGetNames.get_table_name(collection)
                    for collection in Migration.ORIGIN_COLLECTIONS
                ]
            ],
        )
        database_indexes = {
            row["tablename"]: row["indexnames"] for row in curs.fetchall()
        }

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
        for table_name in set(database_indexes.keys()) - set(schema_indexes.keys()):
            drop[table_name] = database_indexes[table_name]

        # Process diff
        for table_name, drop_indexes in drop.items():
            for name, contype in drop_indexes.items():
                if contype in ["u", "p"]:
                    curs.execute(
                        AlterSchemaHelper.get_drop_table_constraint_statement(
                            table_name, name
                        )
                    )
                else:
                    curs.execute(AlterSchemaHelper.get_drop_index_statement(name))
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
                        AlterSchemaHelper.get_create_index_statement(
                            table_name, name, attributes["field"]
                        )
                    )
