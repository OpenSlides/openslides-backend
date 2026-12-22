# Migrations for the Database

Firstly all prerequisites for all upcoming migrations are checked.
For each migration individually first the sql schema diff is applied and then the data manipulated.
The migrations will operate directly on top of the tables but will roll back to the previous state if an error occurs during the migrations.
The backend actions will be blocked/interrupted if the state of the version table isn't overall finalized.

All pending migrations run in one transaction. The framework commits once after all migrations succeed and before updating sequences. If a hook fails, the entire transaction rolls back.
The framework records each migration's state in the `version` table on a separate connection so the failure remains visible after rollback.

The migrations themselves are stored in a subfolder to the `migrations` folder. Each must start with `mig_` and a four‑digit number. The migration itself should be called `migration.py` and define a class like this.
```
class Migration(BaseMigration):  # use MigrationHelper.write_line at any point to write helpful information about the migration process to the stats commands output.
    ORIGIN_COLLECTIONS = []  # collections to be migrated. Used to generate the `replace_tables` in the `version` table.
```
Each hook receives a `MigrationCursor` with `execute()`, `fetchone()`, `fetchall()` and row iteration. It does not expose the underlying connection. Leave transaction control to the framework, including in raw SQL.

The schema alterations should be stored next to it as `schema_diff.sql` which can automatically be generated with the make target `generate-migration-diff`. See the documentation within the executed python script. Other artefacts solely for the use of this migration should also be stored in this folder.

Possible functions in the migration class are optional and defined as follows:
 * check_prerequisites: should check all necessities that need to be set before a migration can complete successfully
 * data_preparation: should do necessary stashing of information that would get lost due to schema changes
 * data_definition: should stay unused but may be useful in very rare cases where the manual diff changes should stay separate from generated ones or where logic needs to be applied to recover something
 * data_manipulation: should alter the data within the tables
 * cleanup: should do all clean‑up tasks that aren’t performed automatically, such as deleting additional temporary tables. This step happens  before any automatic changes.

#### Scripts for setting initial data

There are three ways to execute migrations:

## 1) The `migrate.py` script is the cli entrypoint to execute migrations.
Use python `migrate.py -h` to see all available commands.

## 2) Migrations in dev mode

They are run before the backend starts. It is ensured that is is not scaled, so this is fine regarding race conditions. See `dev/entrypoint.sh` for the usage

## 3) Migrations in production:

See [migration route docs](/docs/migration_route.md).
