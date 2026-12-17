import base64
from typing import cast

from psycopg import sql

from openslides_backend.migrations.migration_helper import MigrationState
from openslides_backend.services.postgresql.db_connection_handling import (
    get_new_os_conn,
)
from openslides_backend.shared.exceptions import BadCodingException
from tests.system.migrations.base_migration_test import BaseMigrationTestCase

from .test_0102_consultation_sequence_setting import get_meeting_data


class TestMigration105(BaseMigrationTestCase):

    migration_number = 105

    def test_0105(self) -> None:
        fields = ["id", "data", "mimetype"]
        model_data = {
            1: {
                "id": 1,
                "data": base64.b64encode(b"Data for id 1").decode(),
                "mimetype": "text/plain",
            },
            3: {
                "id": 3,
                "data": base64.b64encode(b"Data for id 3").decode(),
                "mimetype": "text/plain",
            },
            4: {
                "id": 4,
                "data": base64.b64encode(b"Data for id 4").decode(),
                "mimetype": "text/plain",
            },  # to be deleted
            5: {
                "id": 5,
                "data": base64.b64encode(b"Data for id 5").decode(),
                "mimetype": "text/plain",
            },
            6: {
                "id": 6,
                "data": base64.b64encode(b"Data for id 6").decode(),
                "mimetype": "text/plain",
            },  # to be deleted
            7: {
                "id": 7,
                "data": base64.b64encode(b"Data for id 7").decode(),
                "mimetype": "text/plain",
            },  # to be deleted
            9: {
                "id": 9,
                "data": base64.b64encode(b"Data for id 9").decode(),
                "mimetype": "text/plain",
            },
        }
        self.set_up_organization()
        data = get_meeting_data()
        data.update(
            {
                "mediafile/1": {
                    "title": "title1",
                    "owner_id": "organization/1",
                    "mimetype": "text/plain",
                },
                "mediafile/2": {
                    "title": "title2",
                    "owner_id": "organization/1",
                    "is_directory": True,
                },
                "mediafile/3": {
                    "title": "title3",
                    "owner_id": "organization/1",
                    "mimetype": "text/plain",
                    "parent_id": 2,
                },
                "mediafile/5": {
                    "title": "title4",
                    "owner_id": "meeting/1",
                    "mimetype": "text/plain",
                },
                "mediafile/8": {
                    "title": "title5",
                    "owner_id": "meeting/1",
                    "is_directory": True,
                },
                "mediafile/9": {
                    "title": "title6",
                    "owner_id": "meeting/1",
                    "mimetype": "text/plain",
                    "parent_id": 8,
                },
                "meeting_mediafile/1": {
                    "meeting_id": 1,
                    "mediafile_id": 5,
                    "is_public": True,
                },
                "meeting_mediafile/2": {
                    "meeting_id": 1,
                    "mediafile_id": 8,
                    "is_public": True,
                },
                "meeting_mediafile/3": {
                    "meeting_id": 1,
                    "mediafile_id": 9,
                    "is_public": True,
                },
            }
        )
        self.create_entries(data)
        with get_new_os_conn() as conn:
            with conn.cursor() as curs:
                curs.execute(
                    """DROP SCHEMA IF EXISTS media CASCADE;
CREATE SCHEMA media;

CREATE TABLE media.mediafile_data (
    id int PRIMARY KEY,
    data bytea,
    mimetype varchar(255)
);"""
                )  # WTF postgresql why does the query below still say media.mediafile_data does not exist?!?
                curs.execute(
                    sql.SQL(
                        "INSERT INTO {table_name} ({columns}) VALUES {values};"
                    ).format(
                        table_name=sql.Identifier("media", "mediafile_data"),
                        columns=sql.SQL(", ").join(
                            sql.Identifier(column) for column in fields
                        ),
                        values=sql.SQL(", ").join(
                            [
                                (
                                    sql.SQL("(")
                                    + sql.SQL(", ").join(
                                        sql.Placeholder() for _ in fields
                                    )
                                    + sql.SQL(")")
                                )
                                for id_ in model_data
                            ]
                        ),
                    ),
                    [
                        model_date[field]
                        for model_date in model_data.values()
                        for field in fields
                    ],
                )
                curs.execute("SELECT * FROM media.mediafile_data")
                assert len(curs.fetchall()) == 7
        manager = self.create_migration_manager()

        intermediate_result = self.make_migration_request(manager)
        if intermediate_result["status"] == MigrationState.MIGRATION_FAILED:
            raise BadCodingException(
                f"Migration failed with message: {intermediate_result['exception']}."
            )
        self.wait_for_migration_thread(self.MAX_WAIT)

        self.assert_migration_finalized()
        with get_new_os_conn() as conn:
            with conn.cursor() as curs:
                curs.execute("SELECT * FROM media.mediafile_data ORDER BY id")
                assert len(result := curs.fetchall()) == 4
                expect = [1, 3, 5, 9]
                assert result == [
                    {
                        key: cast(str, value).encode() if key == "data" else value
                        for key, value in date.items()
                    }
                    for id_, date in model_data.items()
                    if id_ in expect
                ]
                curs.execute("DROP SCHEMA media CASCADE;")
