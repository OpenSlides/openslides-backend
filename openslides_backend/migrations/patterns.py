import hashlib
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Literal, NewType, Union

from psycopg import sql

from openslides_backend.shared.exceptions import BadCodingException
from openslides_backend.shared.filters import Filter
from openslides_backend.shared.patterns import Collection

_Table = NewType("_Table", str)
_View = NewType("_View", str)
_Column = NewType("_Column", str)

Table = Union[str, _Table]
View = Union[str, _View]
Column = Union[str, _Column]
Renames = tuple[dict[str, str], dict[str, dict[str, str]]]
JoinType = Literal["inner", "left"]


def get_table_name(
    table_name: str, is_migration: bool = False, is_view: bool = False
) -> str:
    """
    Takes either collection or table name.
    Returns:
        collection name if is_view is True
        collection name + '_m' if is_migration is True
        collection name + '_t' otherwise
    For names longer than 63 characters returns first 56 characters
    plus 7 characters of its md5 hash.
    """
    if is_view:
        if table_name.endswith("_m") or table_name.endswith("_t"):
            table_name = table_name[:-2]
    elif is_migration:
        if not table_name.endswith("_m"):
            if table_name.endswith("_t"):
                table_name = table_name[:-2]
            table_name += "_m"
    elif not table_name.endswith("_t"):
        table_name += "_t"

    if len(table_name) > 63:
        table_name = (
            f"{table_name[:56]}{hashlib.md5(table_name.encode()).hexdigest()[:7]}"
        )
    return table_name


@dataclass
class JoinedTableParts:
    join_type: JoinType
    right_table: str | sql.Composed
    conditions: list[sql.Composable]


@dataclass(frozen=True)
class TableRef:
    """
    A reference to a table or view.

    'is_migration' and 'is_view' define how value of table_name property is built from 'collection':
        is_view = False (default):
            is_migration = False -> collection_t
            is_migration = True -> collection_m
        is_view = True -> collection
    """

    collection: Collection
    is_migration: bool | None = None
    is_view: bool = False

    def __post_init__(self) -> None:
        table_type_settings = [self.is_view, self.is_migration is not None]
        if all(table_type_settings):
            raise BadCodingException(
                "'migration' parameter can only be applied when 'is_view = False'."
            )
        elif not any(table_type_settings):
            raise BadCodingException(
                "One out of 'is_view' and 'migration' must be defined."
            )

    def __eq__(self, other: object) -> bool:
        if isinstance(other, TableRef):
            return self.table_name == other.table_name
        if isinstance(other, str):
            return self.table_name == other
        raise BadCodingException(
            f"Can not compare TableRef object and {type(other).__name__}."
        )

    def __hash__(self) -> int:
        return hash(self.table_name)

    @property
    def table_name(self) -> str:
        return (
            self.collection
            if self.is_view
            else self.get_table_name_function(self.collection, self.is_migration)
        )

    @property
    def get_table_name_function(self) -> Callable:
        """
        Can be re-implemented in the module that imports this dataclass
        if the logic changes.
        """
        return get_table_name


@dataclass(frozen=True)
class ColumnRef:
    """
    A reference to a table or view column.
    """

    column_name: Column
    table: Table | View | None = None

    # column_type needs to be editable since it has to be retrieved from the database
    _column_type: str | None = field(init=False, default=None)

    @property
    def column_type(self) -> str | None:
        return self._column_type

    def set_type(self, value: sql.SQL) -> None:
        if self._column_type is not None:
            raise BadCodingException("'column_type' can not be changed once set.")
        object.__setattr__(self, "_column_type", value)

    @property
    def identifier(self) -> sql.Identifier | sql.Composed:
        identifier = (
            sql.Identifier(self.column_name)
            if self.table is None
            else sql.Identifier(self.table, self.column_name)
        )
        if self.column_type:
            return sql.SQL("{identifier}{type}").format(
                identifier=identifier, type=self.column_type
            )
        return identifier


@dataclass(frozen=True)
class JoinOn:
    """
    Describes a column mapping between a joined table and its left table:
        right_column - column in the joined table
        left_column - matching column in the left table
        left_table - definition of a table that serves as a join target
    """

    right_column: Column
    left_table: TableRef
    left_column: Column


class SourceTable:
    """
    Base dataclass listing the methods for interacting with the source table.
    """

    @property
    def table_ref(self) -> TableRef:
        """
        Re-define in the child dataclass to define the table that should
        serve as the data source.
        """
        raise NotImplementedError()

    @property
    def filter_source_table(self) -> Filter | None:
        """
        Re-define in the child dataclass to define filters to be applied to table_ref.
        """
        raise NotImplementedError()


@dataclass(frozen=True)
class JoinedTable(SourceTable):
    """
    Describes how a table should be joined to other tables:
        right_table - definition of a joined source table
        join_on - columns mappings between the joined table and related left table(s)
        filter_right_table - optional filter applied to the joined table
    """

    right_table: TableRef
    join_on: list[JoinOn]
    filter_right_table: Filter | None = None
    join_type: JoinType = "inner"

    @property
    def table_ref(self) -> TableRef:
        return self.right_table

    @property
    def filter_source_table(self) -> Filter | None:
        return self.filter_right_table


@dataclass(frozen=True)
class FromTable(SourceTable):
    """
    Describes the main source table for data copying:
        source_table - definition of a source table
        filter_from_table - optional filter applied to the table
    """

    source_table: TableRef
    filter_from_table: Filter | None = None

    @property
    def table_ref(self) -> TableRef:
        return self.source_table

    @property
    def filter_source_table(self) -> Filter | None:
        return self.filter_from_table


@dataclass(frozen=True)
class ColumnDataSource:
    """
    Describes how the table/view column is used as the data source.

    One of the options can be defined:
        * source_column - name of the column of the source table/view whose value
          should be copied directly into target_column.
        * value_sql - an sql-expression that describes how the target value should be
          computed from the data from one or multiple columns of the source table.
    """

    target_column: Column
    source_column: Column | None = None
    value_sql: sql.Composable | None = None

    def __post_init__(self) -> None:
        if self.source_column is not None and self.value_sql is not None:
            raise BadCodingException(
                "Only one out of 'source_column' and 'transformed_column_value' can be defined."
            )

    def value(self, source_table: TableRef | None = None) -> ColumnRef | sql.Composable:
        if self.source_column is not None:
            if source_table is None:
                raise BadCodingException(
                    "'source_table' is required when 'source_column' is defined."
                )
            return ColumnRef(self.source_column, source_table.table_name)
        assert self.value_sql is not None
        return self.value_sql


@dataclass(frozen=True)
class TableDataSource:
    """
    Describes how data from a source table is mapped to target columns.

    Attributes:
        source_table: Defines the source table and, for joined tables,
            how it is joined to the existing join tree.
        value_definition: Maps target columns to their corresponding source values.
            If empty, the table is used only as an intermediate join
            or filter and does not provide target values.
    """

    source_table: SourceTable
    value_definition: list[ColumnDataSource] = field(default_factory=list)

    def __post_init__(self) -> None:
        target_columns = [data.target_column for data in self.value_definition]
        if duplicates := [
            column for column, count in Counter(target_columns).items() if count > 1
        ]:
            raise BadCodingException(
                f"'source_data' defines multiple sources for column(s): {duplicates}."
            )

    @property
    def values_map(self) -> dict[Column, ColumnRef | sql.Composable]:
        return {
            data.target_column: data.value(self.source_table.table_ref)
            for data in self.value_definition
        }


class _CopyFromTables:
    """
    Base dataclass describing how target values are built from data
    retrieved from a root source table and its joined tables.

    Attributes:
        joined_sources: Tables joined to the root source table or to
            previously joined tables.
    """

    if TYPE_CHECKING:
        joined_sources: list[TableDataSource]

    @property
    def root_source_table(self) -> TableRef:
        """Return the root table of the JOIN statements."""
        raise NotImplementedError

    @property
    def all_sources(self) -> list[TableDataSource]:
        """Return all data sources in query-processing order."""
        raise NotImplementedError

    @property
    def target_columns(self) -> list[Column]:
        return [
            target_data.target_column
            for data_source in self.all_sources
            for target_data in data_source.value_definition
        ]

    @property
    def select_columns(self) -> list[ColumnRef | sql.Composable]:
        return [
            target_data.value(data_source.source_table.table_ref)
            for data_source in self.all_sources
            for target_data in data_source.value_definition
        ]

    def __post_init__(self) -> None:
        # Check one source per target column
        if duplicates := [
            column
            for column, count in Counter(self.target_columns).items()
            if count > 1
        ]:
            raise BadCodingException(
                f"Multiple sources defined for target column(s): {duplicates}."
            )

        # Check joined sources
        seen_sources = {self.root_source_table}
        for source in self.joined_sources:
            source_table = source.source_table
            if not isinstance(source_table, JoinedTable):
                raise BadCodingException("All 'joined_sources' must use 'JoinedTable'.")
            if not source_table.join_on:
                raise BadCodingException("All joined sources must define 'join_on'.")

            right_table = source_table.table_ref
            for join_on_data in source_table.join_on:
                if right_table == (left_table := join_on_data.left_table):
                    raise BadCodingException(
                        f"Can not join {right_table.table_name} to itself."
                    )
                if left_table not in seen_sources:
                    raise BadCodingException(
                        f"Can not join {right_table.table_name} to {left_table.table_name} "
                        f"because {left_table.table_name} has to be joined first."
                    )
            seen_sources.add(right_table)


@dataclass(frozen=True)
class UpdateFromTables(_CopyFromTables):
    """
    Describes how target values are built from tables joined to the
    target table in an UPDATE operation.

    Attributes:
        target_table: The table being updated and serving as the root
            of the JOIN statements.
        joined_sources: One or more joined tables providing source values
            or serving as intermediate joins or filters.

    All joined sources must use JoinedTable and define at least one join condition.
    Each target column must have exactly one source.
    Joined tables must form a valid join tree rooted at 'target_table'.
    """

    target_table: TableRef
    joined_sources: list[TableDataSource]

    def __post_init__(self) -> None:
        if not self.joined_sources:
            raise BadCodingException("'joined_sources' can not be empty.")
        super().__post_init__()

    @property
    def root_source_table(self) -> TableRef:
        return self.target_table

    @property
    def all_sources(self) -> list[TableDataSource]:
        return self.joined_sources


@dataclass(frozen=True)
class InsertFromTables(_CopyFromTables):
    """
    Describes how target values are built from a root source table and
    optionally joined tables in an INSERT operation.

    Attributes:
        from_source: The root source table providing data for the INSERT.
            Must use FromTable.
        joined_sources: Optional joined tables providing additional source
            values or serving as intermediate joins or filters.

    All joined sources must use JoinedTable and define at least one join condition.
    Each target column must have exactly one source.
    Joined tables must form a valid join tree rooted at from_source.
    """

    from_source: TableDataSource
    joined_sources: list[TableDataSource] = field(default_factory=list)

    def __post_init__(self) -> None:
        if not isinstance(self.from_source.source_table, FromTable):
            raise BadCodingException("'from_source' must use 'FromTable'.")
        super().__post_init__()

    @property
    def root_source_table(self) -> TableRef:
        return self.from_source.source_table.table_ref

    @property
    def all_sources(self) -> list[TableDataSource]:
        return [self.from_source, *self.joined_sources]


@dataclass(frozen=True)
class ArrayDiff:
    """
    Describes changes to an array field.

    At least one operation (add/remove/replace) must be provided.
    All values must have the same type.
    Operations must not contain overlapping or identical values.
    """

    add: set[Any] | None = None
    remove: set[Any] | None = None
    replace: dict[Any, Any] | None = None

    def __post_init__(self) -> None:
        if not self.add and not self.remove and not self.replace:
            raise BadCodingException(
                "At least one of 'add', 'remove' or 'replace' must be provided."
            )
        replace_dict = self.replace or {}
        if (
            len(
                {
                    type(item)
                    for item in [
                        *(self.add or []),
                        *(self.remove or []),
                        *replace_dict.keys(),
                        *replace_dict.values(),
                    ]
                }
            )
            > 1
        ):
            raise BadCodingException(
                "All values in 'add', 'remove' and 'replace' must have the same type."
            )

        errors: list[str] = []
        overlaps: list[tuple[str, str, set[Any]]] = []

        if self.add and self.remove and (overlap := self.add & self.remove):
            overlaps.append(("add", "remove", overlap))
        if self.replace:
            replace_keys = set(self.replace.keys())
            replace_values = set(self.replace.values())
            for parameter, values in [("add", self.add), ("remove", self.remove)]:
                if values and (overlap := values & replace_keys):
                    overlaps.append((parameter, "replace keys", overlap))
            if overlap := replace_keys & replace_values:
                overlaps.append(("replace keys", "replace values", overlap))
            for old, new in self.replace.items():
                if old == new:
                    errors.append(f"Replacement value cannot be identical: {old}")

        for parameter1, parameter2, values in overlaps:
            errors.append(
                f"'{parameter1}' and '{parameter2}' contain should not have the same values "
                f"within one update_array call. Overlapping values: {sorted(list(values))}."
            )
        if errors:
            raise BadCodingException("\n".join(errors))


@dataclass(frozen=True)
class ValuesSource:
    """
    Describes the values used as the source of a mass update.

    'rows' contains dictionaries whose keys identify the columns in the
    generated VALUES table. Each dictionary must contain the same non-empty
    set of columns.

    All columns in 'rows' must exist in the target table.
    2 types of columns have to be present in the dictionaries:
        * columns from 'join_on_columns' - to match source rows with rows
          in the target table
        * columns with tartget values to be written to the target table.

    'column_alias_map' allows to match column aliases with the actual column names.
    """

    rows: list[dict[str, Any]]
    join_on_columns: list[str]
    column_alias_map: dict[str, Column] = field(default_factory=dict)
    alias: str = "v"

    _match_nulls: bool | None = field(init=False, default=None)

    def __post_init__(self) -> None:
        if not self.rows:
            raise BadCodingException("'rows' must not be empty.")
        if any(not row for row in self.rows):
            raise BadCodingException("'rows' must not contain empty dicts.")
        if not self.join_on_columns:
            raise BadCodingException("'join_on_columns' must not be empty.")

        values_columns_set = set(self.values_columns)
        join_on_columns_set = set(self.join_on_columns)
        if len(self.join_on_columns) != len(join_on_columns_set):
            raise BadCodingException("'join_on_columns' must not contain duplicates.")

        if values_columns_set == join_on_columns_set:
            raise BadCodingException(
                "Dictionaries from 'rows' must contain columns "
                "other than 'join_on_columns'."
            )
        elif not join_on_columns_set.issubset(values_columns_set):
            raise BadCodingException(
                "Dictionaries from 'rows' must include all the "
                "columns names from 'join_on_columns'."
            )

        seen: dict[str, set[str]] = {column: set() for column in self.join_on_columns}
        match_nulls = False
        for row in self.rows:
            if set(row) != values_columns_set:
                raise BadCodingException(
                    "All dictionaries in 'values_map' must have the same keys."
                )
            for column in self.join_on_columns:
                value = row[column]
                if value in seen[column]:
                    raise BadCodingException(
                        f"Column {column} from 'join_on_columns' contains duplicates."
                    )
                seen[column].add(value)
                if value is None:
                    match_nulls = True
        object.__setattr__(self, "_match_nulls", match_nulls)

    def column_alias(self, column_name: str) -> Column:
        """
        Name of VALUES column with the source data for the given
        target table column.
        """
        return self.column_alias_map.get(column_name, column_name)

    @property
    def values_columns(self) -> list[Column]:
        """All columns of VALUES."""
        return list(self.rows[0].keys())

    @property
    def data_source_columns(self) -> list[Column]:
        """Columns of VALUES used for building columns assignments."""
        return [
            column
            for column in self.values_columns
            if column not in self.join_on_columns
        ]

    @property
    def target_columns(self) -> list[Column]:
        """Columns of target table to be set."""
        return [self.column_alias(column) for column in self.data_source_columns]

    @property
    def select_columns(self) -> list[ColumnRef]:
        """Columns of VALUES used as data sources."""
        return [ColumnRef(column, self.alias) for column in self.data_source_columns]

    @property
    def match_nulls(self) -> bool:
        """Returns True if at least one of values in join_on_columns is None."""
        assert self._match_nulls is not None
        return self._match_nulls
