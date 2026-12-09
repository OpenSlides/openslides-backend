from openslides_backend.services.postgresql.db_connection_handling import (
    get_new_os_conn,
)
from tests.system.migrations.base_migration_test import BaseMigrationTestCase


class TestMigration101(BaseMigrationTestCase):
    migration_number = 101

    def test_0101(self) -> None:

        self.set_up_organization()
        with get_new_os_conn() as conn:
            with conn.cursor() as curs:
                # Introduce some arbitrary changes to the triggers, to see if they're fully reverted to standard build by the migration
                curs.execute("""
CREATE TRIGGER tr_log_a_bit_too_much AFTER INSERT OR UPDATE OF model_id_user_id OR DELETE ON history_entry_t
FOR EACH ROW EXECUTE FUNCTION log_modified_related_models('user','model_id_user_id','history_entry_ids');
""")
                curs.execute(
                    "DROP TRIGGER tr_constant_speaker_meeting_id ON speaker_t;"
                )
                self.assert_trigger_exists(curs, "tr_log_a_bit_too_much")
                self.assert_trigger_exists(
                    curs, "tr_log_meeting_t_motions_default_workflow_id"
                )
                self.assert_trigger_not_exists(curs, "tr_constant_speaker_meeting_id")

        self.make_migration_request(self.create_migration_manager())

        with get_new_os_conn() as conn:
            with conn.cursor() as curs:
                self.assert_trigger_not_exists(curs, "tr_log_a_bit_too_much")
                self.assert_trigger_exists(
                    curs, "tr_log_meeting_motions_default_workflow_id"
                )
                self.assert_trigger_exists(curs, "tr_constant_speaker_meeting_id")
                # make sure new triggers were created
                for trigger_name in [
                    "tr_log_i_committee_user_ids_from_meeting",
                    "tr_log_d_committee_user_ids_from_meeting",
                    "tr_log_i_user_committee_ids_from_meeting",
                    "tr_log_d_user_committee_ids_from_meeting",
                ]:
                    self.assert_trigger_exists(curs, trigger_name)
