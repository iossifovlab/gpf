from __future__ import annotations

from collections.abc import Generator
from functools import reduce
from typing import Any, cast

import pandas as pd
import sqlglot
from sqlglot import column, expressions, select
from sqlglot.expressions import (
    Null,
    Table,
    alias_,
    delete,
    insert,
    table_,
    values,
)

from gpf.pheno.common import MeasureType
from gpf.utils.duckdb_connect import duckdb_connect
from gpf.utils.sql_utils import glot_and, to_duckdb_transpile
from gpf.variants.attributes import Role, Sex, Status


class PhenoDb:  # pylint: disable=too-many-instance-attributes
    """Class that manages access to phenotype databases."""

    def __init__(
            self, dbfile: str, *, read_only: bool = True,
    ) -> None:
        self.dbfile = dbfile
        self.connection = duckdb_connect(
            f"{dbfile}", read_only=read_only)
        self.family = table_("family")
        self.person = table_("person")
        self.measure = table_("measure")
        self.instrument = table_("instrument")
        self.measure_descriptions = table_("measure_descriptions")
        self.instrument_descriptions = table_("instrument_descriptions")
        self.instrument_values_tables = self.find_instrument_values_tables()
        self.is_legacy = self._is_browser_legacy()

    def _is_browser_legacy(self) -> bool:
        """Handle legacy databases."""
        with self.connection.cursor() as cursor:
            result = cursor.execute("SHOW TABLES").fetchall()
        tables = [row[0] for row in result]
        return bool(
            "instrument_descriptions" not in tables
            or "measure_descriptions" not in tables)

    def find_instrument_values_tables(self) -> dict[str, expressions.Table]:
        """
        Create instrument values tables.

        Each row is basically a list of every measure value in the instrument
        for a certain person.
        """
        query = to_duckdb_transpile(select(
            "instrument_name",
            "table_name",
        ).from_(self.instrument))

        with self.connection.cursor() as cursor:
            results = cursor.execute(query).fetchall()

        return {i_name: table_(t_name) for i_name, t_name in results}

    def get_pedigree_df(self) -> pd.DataFrame:
        """Return individuals data from phenotype database as a dataframe."""
        person_table = self.person
        query: Any = select("*").from_(person_table)
        with self.connection.cursor() as cursor:
            return cursor.execute(to_duckdb_transpile(query)).df()

    def get_persons_df(self) -> pd.DataFrame:
        """Return individuals data from phenotype database as a dataframe."""
        person_table = self.person
        columns = [
            column("family_id", person_table.alias_or_name),
            column("person_id", person_table.alias_or_name),
            column("role", person_table.alias_or_name),
            column("status", person_table.alias_or_name),
            column("sex", person_table.alias_or_name),
        ]
        query: Any = select(*columns).from_(person_table)
        with self.connection.cursor() as cursor:
            df = cursor.execute(to_duckdb_transpile(query)).df()
        return df[["person_id", "family_id", "role", "sex", "status"]]

    def get_measures_df(
        self,
        instrument: str | None = None,
        measure_type: MeasureType | None = None,
    ) -> pd.DataFrame:
        """
        Return data frame containing measures information.

        `instrument` -- an instrument name which measures should be
        returned. If not specified all type of measures are returned.

        `measure_type` -- a type ('continuous', 'ordinal' or 'categorical')
        of measures that should be returned. If not specified all
        type of measures are returned.

        Each row in the returned data frame represents given measure.

        Columns in the returned data frame are: `measure_id`, `measure_name`,
        `instrument_name`, `stats`, `min_value`, `max_value`,
        `value_domain`, `has_probands`, `has_siblings`, `has_parents`,
        `default_filter`.
        """

        measure_table = self.measure

        # Support legacy dbs by conditionally using newer columns
        with self.connection.cursor() as cursor:
            column_descs = cursor.execute("DESCRIBE measure").fetchall()
            column_names = [col[0] for col in column_descs]

            if "histogram_config" in column_names:
                hist_config_column = column(
                    "histogram_config",
                    measure_table.alias_or_name,
                )
            else:
                hist_config_column = alias_(Null(), "histogram_config")

        columns = [
            column("measure_id", measure_table.alias_or_name),
            column("instrument_name", measure_table.alias_or_name),
            column("measure_name", measure_table.alias_or_name),
            column("measure_type", measure_table.alias_or_name),
            column("value_type", measure_table.alias_or_name),
            column("histogram_type", measure_table.alias_or_name),
            hist_config_column,
            column("individuals", measure_table.alias_or_name),
            column("default_filter", measure_table.alias_or_name),
            column("values_domain", measure_table.alias_or_name),
            column("min_value", measure_table.alias_or_name),
            column("max_value", measure_table.alias_or_name),
        ]
        query: Any = select(*columns).from_(
            measure_table,
        )

        measure_table_instrument_name_col = column(
            "instrument_name", measure_table.alias_or_name)
        measure_table_measure_id_col = column(
            "measure_id", measure_table.alias_or_name)

        if not self.is_legacy:
            instrument_descriptions_instrument_name_col = column(
                "instrument_name", self.instrument_descriptions.alias_or_name)
            instrument_descriptions_description_col = column(
                "description", self.instrument_descriptions.alias_or_name)

            query = query.join(
                    self.instrument_descriptions,
                    on=sqlglot.condition(
                        measure_table_instrument_name_col.eq(
                            instrument_descriptions_instrument_name_col,
                        ),
                    ),
                    join_type="LEFT OUTER",
                )
            query = query.select(instrument_descriptions_description_col.as_(
                "instrument_description"))

            measure_descriptions_measure_id_col = column(
                "measure_id", self.measure_descriptions.alias_or_name)
            measure_descriptions_description_col = column(
                "description", self.measure_descriptions.alias_or_name)

            query = query.join(
                    self.measure_descriptions,
                    on=sqlglot.condition(
                        measure_table_measure_id_col.eq(
                            measure_descriptions_measure_id_col,
                        ),
                    ),
                    join_type="LEFT OUTER",
                )
            query = query.select(measure_descriptions_description_col)
        else:
            query = query.select(alias_(Null(), "instrument_description"))
            query = query.select(alias_(Null(), "description"))

        query = query.where(f"{columns[3].sql()} IS NOT NULL")

        if instrument is not None:
            query = query.where(columns[1].eq(instrument))
        if measure_type is not None:
            query = query.where(columns[3].eq(measure_type.value))

        # A join gives no row order: keep the order of the measure table.
        query = query.order_by(
            column("rowid", measure_table.alias_or_name))

        with self.connection.cursor() as cursor:
            df = cursor.execute(to_duckdb_transpile(query)).df()

        for name in (
            "instrument_description", "description", "histogram_config",
        ):
            df[name] = pd.Series(
                [None if pd.isna(value) else str(value) for value in df[name]],
                index=df.index,
                dtype=object,
            )

        df_columns = [
            "measure_id",
            "measure_name",
            "instrument_name",
            "instrument_description",
            "description",
            "individuals",
            "measure_type",
            "value_type",
            "histogram_type",
            "histogram_config",
            "default_filter",
            "values_domain",
            "min_value",
            "max_value",
        ]
        return df[df_columns]

    @staticmethod
    def _collect_instrument_tables(
        measure_ids: list[str],
    ) -> dict[str, Table]:
        """Map each values table name of the measure IDs to its table."""
        instrument_tables: dict[str, Table] = {}
        for measure_id in measure_ids:
            instrument, _ = measure_id.split(".", maxsplit=1)
            table_name = generate_instrument_table_name(instrument)
            instrument_tables[table_name] = table_(table_name)
        return instrument_tables

    @staticmethod
    def _build_instrument_people(
        instrument_tables: dict[str, Table],
    ) -> expressions.Subquery:
        """Build the union of the people of each instrument table."""
        union_queries = [
            select(
                column("person_id", table.alias_or_name),
                column("family_id", table.alias_or_name),
                column("role", table.alias_or_name),
                column("status", table.alias_or_name),
                column("sex", table.alias_or_name),
            ).from_(table)
            for table in instrument_tables.values()
        ]
        return reduce(
            lambda left, right: left.union(right),  # type: ignore
            union_queries,
        ).subquery(alias="instrument_people")

    @staticmethod
    def _add_measure_columns(
        query: expressions.Select,
        measure_ids: list[str],
        instrument_tables: dict[str, Table],
        person_id_col: expressions.Column,
        output_cols: list[expressions.Column],
    ) -> expressions.Select:
        """Add one column for each measure and one join per table."""
        joined = set()
        for measure_id in measure_ids:
            instrument, measure = measure_id.split(".", maxsplit=1)
            table_name = generate_instrument_table_name(instrument)
            instrument_table = instrument_tables[table_name]
            if table_name not in joined:
                left_col = person_id_col.sql()
                right_col = column(
                    "person_id", instrument_table.alias_or_name,
                ).sql()
                measure_col = column(
                    safe_db_name(measure),
                    instrument_table.alias_or_name,
                    quoted=True,
                ).as_(measure_id)
                query = query.select(
                    measure_col,
                ).join(
                    instrument_table,
                    on=f"{left_col} = {right_col}",
                    join_type="FULL OUTER",
                )
                joined.add(table_name)
            else:
                measure_col = column(
                    safe_db_name(measure),
                    instrument_table.alias_or_name,
                ).as_(measure_id)
                query = query.select(
                    measure_col,
                )
            output_cols.append(cast(expressions.Column, measure_col))
        return query

    @staticmethod
    def _build_person_filters(
        instrument_people: expressions.Subquery,
        person_id_col: expressions.Column,
        person_ids: list[str] | None,
        family_ids: list[str] | None,
        roles: list[Role] | None,
    ) -> tuple[list[expressions.Expression], bool]:
        """Build the IN filters and tell if any filter list is empty."""
        empty_result = False
        cols_in: list[expressions.Expression] = []
        if person_ids is not None:
            if len(person_ids) == 0:
                empty_result = True
            else:
                cols_in.append(person_id_col.isin(*person_ids))
        if family_ids is not None:
            if len(family_ids) == 0:
                empty_result = True
            else:
                col = column(
                    "family_id",
                    instrument_people.alias_or_name,
                )
                cols_in.append(col.isin(*family_ids))
        if roles is not None:
            if len(roles) == 0:
                empty_result = True
            else:
                col = column(
                    "role",
                    instrument_people.alias_or_name,
                )
                cols_in.append(col.isin(*[r.value for r in roles]))
        return cols_in, empty_result

    def _get_measure_values_query(
        self,
        measure_ids: list[str],
        person_ids: list[str] | None = None,
        family_ids: list[str] | None = None,
        roles: list[Role] | None = None,
    ) -> tuple[str, list[expressions.Column]]:
        assert isinstance(measure_ids, list)
        assert len(measure_ids) >= 1
        assert len(self.instrument_values_tables) > 0

        instrument_tables = self._collect_instrument_tables(measure_ids)
        instrument_people = self._build_instrument_people(instrument_tables)

        person_id_col = column("person_id", instrument_people.alias_or_name)

        output_cols = [
            person_id_col,
            column("family_id", instrument_people.alias_or_name),
            column("role", instrument_people.alias_or_name),
            column("status", instrument_people.alias_or_name),
            column("sex", instrument_people.alias_or_name),
        ]

        query = select(*output_cols).from_(instrument_people)
        query = self._add_measure_columns(
            query, measure_ids, instrument_tables, person_id_col, output_cols,
        )

        cols_in, empty_result = self._build_person_filters(
            instrument_people, person_id_col, person_ids, family_ids, roles,
        )

        query = query.order_by(person_id_col)

        if cols_in:
            query = query.where(reduce(glot_and, cols_in))

        if empty_result:
            query = query.where("1=2")

        return (
            to_duckdb_transpile(query),
            output_cols,
        )

    def get_people_measure_values(
        self,
        measure_ids: list[str],
        person_ids: list[str] | None = None,
        family_ids: list[str] | None = None,
        roles: list[Role] | None = None,
    ) -> Generator[dict[str, Any], None, None]:
        """Yield lines from measure values tables."""
        query, output_cols = self._get_measure_values_query(
            measure_ids, person_ids, family_ids, roles,
        )
        with self.connection.cursor() as cursor:
            result = cursor.execute(query)

            for row in result.fetchall():
                output = {
                    col.alias_or_name: row[idx]
                    for idx, col in enumerate(output_cols)
                }
                output["role"] = Role.to_name(output["role"])
                output["status"] = Status.to_name(output["status"])
                output["sex"] = Sex.to_name(output["sex"])
                yield output

    def get_people_measure_values_df(
        self,
        measure_ids: list[str],
        person_ids: list[str] | None = None,
        family_ids: list[str] | None = None,
        roles: list[Role] | None = None,
    ) -> pd.DataFrame:
        """Return dataframe from measure values tables."""
        query, _ = self._get_measure_values_query(
            measure_ids,
            person_ids=person_ids,
            family_ids=family_ids,
            roles=roles,
        )

        with self.connection.cursor() as cursor:
            result = cursor.execute(query)

            df = result.df()
            df["sex"] = df["sex"].transform(Sex.from_value)
            df["status"] = df["status"].transform(Status.from_value)
            df["role"] = df["role"].transform(Role.from_value)
            return df

    def save_descriptions(
        self,
        table: Table,
        descriptions: dict[str, str],
    ) -> None:
        """Save instrument or measure descriptions."""
        descriptions_table = table.alias_or_name
        with self.connection.cursor() as cursor:
            delete_rows = delete(table.alias_or_name)
            query = insert(
                values([tuple(i) for i in descriptions.items()]),
                descriptions_table,
            )
            cursor.execute(to_duckdb_transpile(delete_rows))
            cursor.execute(to_duckdb_transpile(query))


def safe_db_name(name: str) -> str:
    """Convert a string to a db-friendly string."""
    if name == "":
        raise ValueError("The name cannot be empty")
    name = name.replace(".", "_").replace("-", "_").replace(" ", "_").lower()
    name = name.replace("/", "_").strip()
    if name[0].isdigit():
        name = f"_{name}"
    return name


def generate_instrument_table_name(instrument_name: str) -> str:
    instrument_name = safe_db_name(instrument_name)
    return f"{instrument_name}_measure_values"
