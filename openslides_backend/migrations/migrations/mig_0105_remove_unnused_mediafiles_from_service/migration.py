from psycopg import Cursor
from psycopg.rows import DictRow

from openslides_backend.migrations.base import BaseMigration


class Migration(BaseMigration):
    """
    Removes all unused mediafiles from the mediaservice.
    """

    ORIGIN_COLLECTIONS = ["mediafile"]

    @staticmethod
    def data_definition(curs: Cursor[DictRow]) -> None:
        curs.execute(
            "SELECT m.id, m.mimetype, m.data FROM media.mediafile_data m LEFT JOIN mediafile ON m.id = mediafile.id WHERE mediafile.is_directory = 't' OR mediafile.id IS NULL;"
        )
        if (mediafile_data := curs.fetchall()) is not None:
            ids = [date["id"] for date in mediafile_data]
            placeholders = ", ".join(["%s"] * len(ids))
            curs.execute(
                f"DELETE FROM media.mediafile_data WHERE id IN ({placeholders});", ids
            )
