from psycopg import sql

from openslides_backend.migrations.migrations.mig_0103_update_indexes.indexes import (
    schema_indexes,
)
from openslides_backend.services.postgresql.db_connection_handling import (
    get_new_os_conn,
)
from tests.system.migrations.base_migration_test import BaseMigrationTestCase


class TestMigration103(BaseMigrationTestCase):
    migration_number = 103

    def test_0103(self) -> None:
        schema_and_corrupt_constraints = (
            (
                "meeting_t",
                "unique_meeting_external_id",
                "meeting_m_external_id_key",
                "external_id",
            ),
            (
                "meeting_t",
                "unique_meeting_default_group_id",
                "meeting_m_default_group_id_key",
                "default_group_id",
            ),
            (
                "meeting_mediafile_t",
                "unique_meeting_mediafile_mediafile_id_meeting_id",
                "meeting_mediafile_m_mediafile_id_meeting_id_key",
                "mediafile_id, meeting_id",
            ),
            (
                "mediafile_t",
                "unique_mediafile_title_parent_id_owner_id",
                "mediafile_m_title_parent_id_owner_id_key",
                "title, parent_id, owner_id",
            ),
            (
                "assignment_t",
                "unique_assignment_sequential_number_meeting_id",
                "assignment_m_sequential_number_meeting_id_key",
                "sequential_number, meeting_id",
            ),
            (
                "gm_tag_tagged_ids_t",
                "unique_tag_id_tagged_id",
                "gm_tag_tagged_ids_m_tag_id_tagged_id_key",
                "tag_id, tagged_id",
            ),
            (
                "nm_chat_group_read_group_ids_group_t",
                "pk_nm_chat_group_read_group_ids_group_t",
                "nm_chat_group_read_group_ids_group_m_pkey",
                "chat_group_id, group_id",
            ),
        )
        schema_and_corrupt_indexes = (
            (
                "idx_nm_chat_group_read_group_ids_group_t_chat_group_id",
                "nm_chat_group_read_group_ids_group_m_chat_group_id_idx",
            ),
            (
                "idx_nm_chat_group_read_group_ids_group_t_group_id",
                "nm_chat_group_read_group_ids_group_m_group_id_idx",
            ),
            (
                "idx_gm_tag_tagged_ids_t_tagged_id_agenda_item_id",
                "gm_tag_tagged_ids_m_tagged_id_agenda_item_id_idx",
            ),
        )
        removed_indexes = [
            "idx_agenda_item_t_content_object_id_motion_id",
            "idx_agenda_item_t_content_object_id_motion_block_id",
            "idx_agenda_item_t_content_object_id_assignment_id",
            "idx_agenda_item_t_content_object_id_topic_id",
            "idx_committee_t_default_meeting_id",
            "idx_list_of_speakers_t_content_object_id_motion_id",
            "idx_list_of_speakers_t_content_object_id_motion_block_id",
            "idx_list_of_speakers_t_content_object_id_assignment_id",
            "idx_list_of_speakers_t_content_object_id_topic_id",
            "idx_list_of_speakers_t_content_object_id_meeting_mediafile_id",
            "idx_meeting_t_motions_default_workflow_id",
            "idx_meeting_t_motions_default_amendment_workflow_id",
            "idx_meeting_t_logo_projector_main_id",
            "idx_meeting_t_logo_projector_header_id",
            "idx_meeting_t_logo_web_header_id",
            "idx_meeting_t_logo_pdf_header_l_id",
            "idx_meeting_t_logo_pdf_header_r_id",
            "idx_meeting_t_logo_pdf_footer_l_id",
            "idx_meeting_t_logo_pdf_footer_r_id",
            "idx_meeting_t_logo_pdf_ballot_paper_id",
            "idx_meeting_t_font_regular_id",
            "idx_meeting_t_font_italic_id",
            "idx_meeting_t_font_bold_id",
            "idx_meeting_t_font_bold_italic_id",
            "idx_meeting_t_font_monospace_id",
            "idx_meeting_t_font_chyron_speaker_name_id",
            "idx_meeting_t_font_projector_h1_id",
            "idx_meeting_t_font_projector_h2_id",
            "idx_meeting_t_reference_projector_id",
            "idx_meeting_t_list_of_speakers_countdown_id",
            "idx_meeting_t_poll_countdown_id",
            "idx_meeting_t_default_group_id",
            "idx_meeting_t_admin_group_id",
            "idx_meeting_t_anonymous_group_id",
            "idx_motion_workflow_t_first_state_id",
            "idx_option_t_content_object_id_poll_candidate_list_id",
            "idx_organization_t_theme_id",
            "idx_poll_t_global_option_id",
        ]
        constraints_to_drop = [
            constraints[2] for constraints in schema_and_corrupt_constraints
        ]
        indexes_to_drop = (
            [constraints[1] for constraints in schema_and_corrupt_indexes]
            + removed_indexes
            + ["meeting_m_default_group_id_idx"]
        )
        constraints_to_create = {
            constraints[1]: constraints[3]
            for constraints in schema_and_corrupt_constraints
        }
        indexes_to_create = [
            constraints[0] for constraints in schema_and_corrupt_indexes
        ]
        with get_new_os_conn() as conn:
            with conn.cursor() as curs:
                # Introduce some arbitrary changes to the triggers, to see if they're fully reverted to standard build by the migration
                for (
                    table,
                    schema_constraint,
                    corrupted_constraint,
                    _,
                ) in schema_and_corrupt_constraints:
                    curs.execute(
                        sql.SQL(
                            "ALTER TABLE {table} RENAME CONSTRAINT {schema_constraint} TO {corrupted_constraint};"
                        ).format(
                            table=sql.Identifier(table),
                            schema_constraint=sql.Identifier(schema_constraint),
                            corrupted_constraint=sql.Identifier(corrupted_constraint),
                        )
                    )
                curs.execute(
                    "CREATE INDEX meeting_m_default_group_id_idx ON meeting_t (default_group_id);"
                )
                for schema_index, corrupted_index in schema_and_corrupt_indexes:
                    curs.execute(
                        sql.SQL(
                            "ALTER INDEX {schema_index} RENAME TO {corrupted_index};"
                        ).format(
                            schema_index=sql.Identifier(schema_index),
                            corrupted_index=sql.Identifier(corrupted_index),
                        )
                    )
                for constraint in constraints_to_drop:
                    self.assert_table_constraint_exists(curs, constraint)
                for constraint in constraints_to_create.keys():
                    self.assert_table_constraint_not_exists(curs, constraint)
                for index in indexes_to_drop:
                    self.assert_index_exists(curs, index)
                for index in indexes_to_create:
                    self.assert_index_not_exists(curs, index)

        self.make_migration_request(self.create_migration_manager_with_logger())
        self.assertEqual(
            self.logger.debug.call_count,
            self._get_expected_logs_count(
                constraints_to_create, indexes_to_create, indexes_to_drop
            ),
        )

        with get_new_os_conn() as conn:
            with conn.cursor() as curs:
                for constraint in constraints_to_drop:
                    self.assert_table_constraint_not_exists(curs, constraint)
                for index in indexes_to_drop:
                    self.assert_index_not_exists(curs, index)

                for constraint, on_columns in constraints_to_create.items():
                    self.assert_table_constraint_exists(curs, constraint)
                    if constraint == "pk_nm_chat_group_read_group_ids_group_t":
                        continue

                    # Check unique constraints recreated correctly
                    row = curs.execute(f"""
                            SELECT
                                split_part(split_part(i.indexdef, '(', 2), ')', 1 ) as on_columns,
                                c.nulls_distinct,
                                c.is_deferrable,
                                c.initially_deferred
                            FROM pg_indexes i
                            JOIN information_schema.table_constraints c
                            ON c.constraint_name = i.indexname
                            WHERE i.indexname = '{constraint}';""").fetchone()
                    assert row == {
                        "on_columns": on_columns,
                        "nulls_distinct": (
                            "NO"
                            if constraint == "unique_mediafile_title_parent_id_owner_id"
                            else "YES"
                        ),
                        "is_deferrable": (
                            "NO" if constraint == "unique_tag_id_tagged_id" else "YES"
                        ),
                        "initially_deferred": "NO",
                    }

                # Check unique constraints with correct names recreated with deferrable
                for constraint in [
                    "unique_chat_group_meeting_id_name",
                    "unique_gender_name",
                    "unique_meeting_logo_projector_header_id",
                    "unique_list_of_speakers_content_object_id_motion_block_id",
                    "unique_meeting_mediafile_id_attachment_id",
                ]:
                    row = curs.execute(f"""
                        SELECT
                            is_deferrable,
                            initially_deferred
                        FROM information_schema.table_constraints
                        WHERE constraint_name = '{constraint}';""").fetchone()
                    assert row == {
                        "is_deferrable": (
                            "NO"
                            if constraint == "unique_meeting_mediafile_id_attachment_id"
                            else "YES"
                        ),
                        "initially_deferred": "NO",
                    }

                # Check primary key recreated correctly
                row = curs.execute("""
                        SELECT
                            split_part(split_part(indexdef, '(', 2), ')', 1 ) as on_columns
                        FROM pg_indexes
                        WHERE indexname = 'pk_nm_chat_group_read_group_ids_group_t';
                    """).fetchone()
                assert row == {"on_columns": "chat_group_id, group_id"}

                # Check indexes recreated correctly
                for index in indexes_to_create:
                    self.assert_index_exists(curs, index)
                    row = curs.execute(f"""
                            SELECT
                                split_part(split_part(indexdef, '(', 2), ')', 1 ) as on_columns
                            FROM pg_indexes
                            WHERE indexname = '{index}';
                        """).fetchone()
                    assert row == {"on_columns": index.split("_t_")[1]}

                # Check correct primary keys not dropped
                for pk in [
                    "pk_nm_motion_identical_motion_ids_motion_t",
                    "committee_t_pkey",
                ]:
                    self.assert_table_constraint_exists(curs, pk)

                # Check indexes from schema not dropped
                for index in [
                    "idx_nm_committee_all_child_ids_committee_t_all_parent_id",
                    "idx_nm_committee_all_child_ids_committee_t_all_child_id",
                    "idx_gm_motion_recommendation_extension_reference_ids_t_m81631d0",
                    "idx_gm_motion_recommendation_extension_reference_ids_t_r6488b59",
                    "idx_gm_motion_recommendation_extension_reference_ids_t_r1489537",
                    "idx_history_entry_t_model_id_user_id",
                    "idx_history_entry_t_model_id_motion_id",
                    "idx_history_entry_t_model_id_assignment_id",
                    "idx_history_entry_t_position_id",
                ]:
                    self.assert_index_exists(curs, index)

    @staticmethod
    def _get_expected_logs_count(
        constraints_to_recreate: dict[str, str],
        indexes_to_recreate: list[str],
        indexes_to_drop: list[str],
    ) -> int:
        # All unique constraints have to be recreated
        # Filtering to exclude the overlap with the corrupted names
        count_to_recreate = (
            len(
                [
                    index_name
                    for table, indexes in schema_indexes.items()
                    for index_name, index_def in indexes.items()
                    if index_def["contype"] == "u"
                    and index_name not in constraints_to_recreate
                ]
            )
            + len(constraints_to_recreate)
            + len(indexes_to_recreate)
        )
        count_to_drop = len(indexes_to_drop) - len(indexes_to_recreate)
        # 2 additional calls:
        #   - Create WSGI application
        #   - Select query at the migration start
        return count_to_recreate * 2 + count_to_drop + 2
