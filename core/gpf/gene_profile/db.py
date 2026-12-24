import logging
import time
from collections.abc import Iterable
from copy import copy
from typing import Any

import duckdb
import numpy as np
from box import Box
from sqlglot import column, select
from sqlglot.expressions import (
    ColumnConstraint,
    ColumnDef,
    Create,
    DataType,
    PrimaryKeyColumnConstraint,
    Schema,
    insert,
    table_,
    update,
    values,
)

from gpf.gene_profile.statistic import GPStatistic
from gpf.utils.duckdb_connect import duckdb_connect
from gpf.utils.sql_utils import to_duckdb_transpile

logger = logging.getLogger(__name__)


class UnknownSortColumnError(ValueError):
    """Raised when a sort column is not a column of the gene profile table."""


def _load_sqlite_extension() -> None:
    """Install and load the DuckDB sqlite extension for legacy sqlite gpdb."""
    with duckdb_connect() as connection:
        connection.execute("INSTALL sqlite;")
        connection.execute("LOAD sqlite;")


class GeneProfileDB:
    """
    Class for managing the gene profile database.

    Uses SQLite for DB management and supports loading
    and storing to filesystem.
    Has to be supplied a configuration and a path to which to read/write
    the SQLite DB.
    """

    PAGE_SIZE = 50

    def __init__(
        self,
        configuration: Box | dict | None,
        dbfile: str,
    ):
        _load_sqlite_extension()

        self.dbfile = dbfile
        self.configuration = \
            GeneProfileDBWriter.build_configuration(configuration)
        self.table = table_("gene_profile")
        self.gene_sets_categories = {}
        if len(self.configuration.keys()):
            for category in self.configuration["gene_sets"]:
                category_name = category["category"]
                for gene_set in category["sets"]:
                    collection_id = gene_set["collection_id"]
                    set_id = gene_set["set_id"]
                    full_gene_set_id = f"{collection_id}_{set_id}"
                    self.gene_sets_categories[full_gene_set_id] = category_name

    def get_gp(self, gene_symbol: str) -> GPStatistic | None:
        """
        Query a GP by gene_symbol and return the row as statistic.

        Returns None if gene_symbol is not found within the DB.
        """
        query = select("*") \
            .from_(self.table) \
            .where(column("symbol_name").eq(gene_symbol))
        with duckdb_connect(f"{self.dbfile}", read_only=True) as connection:
            rows = connection.execute(
                to_duckdb_transpile(query),
            ).df().replace({np.nan: None}).to_dict("records")
        if len(rows) == 0:
            return None
        if len(rows) > 1:
            raise ValueError(
                f"More than one gene profile with symbol name {gene_symbol}",
            )
        return self.gp_from_table_row_single_view(rows[0])

    def gp_from_table_row(self, row: dict) -> dict:
        """Build an GPStatistic from internal DB row."""
        result = {}

        result["geneSymbol"] = row["symbol_name"]
        result.update(self._gene_score_cells(row))
        result.update(self._gene_set_cells(row))
        result.update(self._dataset_cells(row))

        return result

    def _gene_score_cells(self, row: dict) -> dict:
        """Build the gene score cells of a table row."""
        cells = {}
        for gs_category in self.configuration["gene_scores"]:
            category_name = gs_category["category"]
            for score in gs_category["scores"]:
                score_name = score["score_name"]
                value = row[f"{category_name}_{score_name}"]
                cells[".".join([category_name, score_name])] = \
                    value or None
        return cells

    def _gene_set_cells(self, row: dict) -> dict:
        """Build the gene set cells of a table row."""
        cells = {}
        for gs_category in self.configuration["gene_sets"]:
            category_name = gs_category["category"]
            for gene_set in gs_category["sets"]:
                set_id = gene_set["set_id"]
                collection_id = gene_set["collection_id"]
                full_gs_id = f"{collection_id}_{set_id}"
                cells[".".join([f"{category_name}_rank", set_id])] = \
                    "\u2713" if row[full_gs_id] else None
        return cells

    def _dataset_cells(self, row: dict) -> dict:
        """Build the variant count cells of a table row."""
        cells = {}
        for dataset_id, filters in self.configuration["datasets"].items():
            for person_set in filters["person_sets"]:
                set_name = person_set["set_name"]
                for statistic in filters["statistics"]:
                    statistic_id = statistic["id"]
                    count = row[
                        f"{dataset_id}_{set_name}_{statistic_id}"
                    ]
                    rate = row[
                        f"{dataset_id}_{set_name}_{statistic_id}_rate"
                    ]
                    cells[".".join([dataset_id, set_name, statistic_id])] = \
                        self._count_cell(count, rate)
        return cells

    @staticmethod
    def _count_cell(count: float | None, rate: float | None) -> str | None:
        """Format a variant count, with its rate when the rate is known."""
        if not count:
            return None
        if rate is None:
            return str(count)
        return f"{count} ({round(rate, 2)})"

    def gp_from_table_row_single_view(self, row: dict) -> GPStatistic:
        """Create an GPStatistic from single view row."""
        # pylint: disable=too-many-locals
        config = self.configuration
        gene_symbol = row["symbol_name"]
        gene_scores: dict[str, dict] = {}
        for gs_category in config["gene_scores"]:
            category_name = gs_category["category"]
            gene_scores[category_name] = {}
            for score in gs_category["scores"]:
                score_name = score["score_name"]
                full_score_id = f"{category_name}_{score_name}"
                gene_scores[category_name][score_name] = {
                    "value": row[full_score_id],
                    "format": score["format"],
                }

        gene_sets_categories = config["gene_sets"]
        gene_sets = []
        for gs_category in gene_sets_categories:
            category_name = gs_category["category"]
            for gene_set in gs_category["sets"]:
                set_id = gene_set["set_id"]
                collection_id = gene_set["collection_id"]
                full_gs_id = f"{collection_id}_{set_id}"
                if row[full_gs_id] == 1:
                    gene_sets.append(full_gs_id)

        variant_counts = {}
        for dataset_id, filters in config["datasets"].items():
            current_counts: dict[str, dict] = {}
            for person_set in filters["person_sets"]:
                set_name = person_set["set_name"]
                for statistic in filters["statistics"]:
                    statistic_id = statistic["id"]
                    counts = current_counts.get(set_name)
                    if not counts:
                        current_counts[set_name] = {}
                        counts = current_counts[set_name]

                    count = row[
                        f"{dataset_id}_{set_name}_{statistic_id}"
                    ]
                    rate = row[
                        f"{dataset_id}_{set_name}_{statistic_id}_rate"
                    ]
                    counts[statistic_id] = {
                        "count": count,
                        "rate": rate,
                    }
            variant_counts[dataset_id] = current_counts

        return GPStatistic(
            gene_symbol, gene_sets,
            gene_scores, variant_counts,
        )

    def _transform_sort_by(self, sort_by: str) -> str:
        sort_by_tokens = sort_by.split(".")
        if sort_by.startswith("gene_set_"):
            sort_by = sort_by.replace("gene_set_", "", 1)
        if "_rank" in sort_by_tokens[0]:
            collection_id = ""
            category = sort_by_tokens[0].replace("_rank", "")
            if len(sort_by_tokens) == 2:
                for gs_category in self.configuration["gene_sets"]:
                    if gs_category["category"] != category:
                        continue
                    for gene_set in gs_category["sets"]:
                        if gene_set["set_id"] == sort_by_tokens[1]:
                            collection_id = gene_set["collection_id"]
                sort_by = ".".join((collection_id, sort_by_tokens[1]))
        return sort_by.replace(".", "_")

    def _table_columns(
        self, connection: duckdb.DuckDBPyConnection,
    ) -> set[str]:
        """Return the column names of the gene profile table."""
        rows = connection.execute(
            f"DESCRIBE {self.table.alias_or_name}",
        ).fetchall()
        return {row[0] for row in rows}

    def query_gps(
        self,
        page: int,
        symbol_like: str | None = None,
        sort_by: str | None = None,
        order: str | None = None,
    ) -> list:
        """
        Perform paginated query and return list of GPs.

        Parameters:
            page - Which page to fetch.
            symbol_like - Which gene symbol to search for, supports
            incomplete search
            sort_by - Column to sort by
            order - "asc" or "desc"

        Raises ValueError if sort_by does not name a column of the
        gene profile table.
        """
        query = select("*").from_(self.table)
        if symbol_like:
            query = query.where(
                column(
                    "symbol_name",
                    table=self.table.alias_or_name,
                ).ilike(f"%{symbol_like}%"),
            )

        # Can't have multiple connections with sqlite db alive when
        # one of those does a 'write' action. That's why connect here:
        with duckdb_connect(f"{self.dbfile}", read_only=True) as connection:
            if sort_by is not None:
                sort_column = self._transform_sort_by(sort_by)
                if sort_column not in self._table_columns(connection):
                    raise UnknownSortColumnError(
                        f"unknown sort column: {sort_by!r}",
                    )
                sort_term = column(sort_column, quoted=True)
                query = query.order_by(
                    sort_term.desc() if order in (None, "desc")
                    else sort_term.asc(),
                )

            if page is not None:
                query = query.limit(self.PAGE_SIZE).offset(
                    self.PAGE_SIZE * (page - 1),
                )

            return connection.execute(
                to_duckdb_transpile(query),
            ).df().replace({np.nan: None}).to_dict("records")

    def list_symbols(
        self, page: int, symbol_like: str | None = None,
    ) -> list[str]:
        """
        Perform paginated query and return list of gene symbols.

        Parameters:
            page - Which page to fetch.
            symbol_like - Which gene symbol to search for, supports
            incomplete search
        """
        query = select(
            column(
                "symbol_name",
                table=self.table.alias_or_name,
            ),
        ).from_(self.table)
        if symbol_like:
            query = query.where(
                column(
                    "symbol_name",
                    table=self.table.alias_or_name,
                ).ilike(f"{symbol_like}%"),
            )

        query = query.order_by("symbol_name ASC")

        if page is not None:
            query = query.limit(self.PAGE_SIZE).offset(
                self.PAGE_SIZE * (page - 1),
            )

        with duckdb_connect(f"{self.dbfile}", read_only=True) as connection:
            return [
                row["symbol_name"] for row in connection.execute(
                    to_duckdb_transpile(query),
                ).df().replace({np.nan: None}).to_dict("records")
            ]


class GeneProfileDBWriter:
    """
    Class for managing the gene profile database.

    Uses SQLite for DB management and supports loading
    and storing to filesystem.
    Has to be supplied a configuration and a path to which to read/write
    the SQLite DB.
    """

    def __init__(
        self,
        configuration: Box | dict | None,
        dbfile: str,
    ):
        _load_sqlite_extension()

        self.dbfile = dbfile
        self.configuration = \
            GeneProfileDBWriter.build_configuration(configuration)
        self.create_gp_table()
        self.gene_sets_categories = {}
        if len(self.configuration.keys()):
            for category in self.configuration["gene_sets"]:
                category_name = category["category"]
                for gene_set in category["sets"]:
                    collection_id = gene_set["collection_id"]
                    set_id = gene_set["set_id"]
                    full_gene_set_id = f"{collection_id}_{set_id}"
                    self.gene_sets_categories[full_gene_set_id] = category_name

    @classmethod
    def build_configuration(cls, configuration: Box | dict | None) -> dict:
        """
        Perform a transformation on a given configuration.

        The configuration is transformed to an internal version with more
        specific information on order and ranks.
        """
        if configuration is None:
            return {}
        order = configuration.get("order")
        order_keys = [
            gene_set["category"] + "_rank"
            for gene_set in configuration["gene_sets"]
        ]
        order_keys.extend(
            gene_score["category"]
            for gene_score in configuration["gene_scores"]
        )
        order_keys.extend(configuration["datasets"].keys())
        if order is None:
            configuration["order"] = order_keys
        else:
            total_categories_count = \
                len(configuration["gene_sets"]) + \
                len(configuration["gene_scores"]) + \
                len(configuration["datasets"])
            assert all(x in order_keys for x in order), \
                "Given GP order has invalid entries"
            assert len(order) == total_categories_count, \
                "Given GP order is missing items"

        return copy(configuration)

    def drop_gp_table(self) -> None:
        with duckdb_connect(f"{self.dbfile}") as connection:
            connection.execute("DROP TABLE IF EXISTS gene_profile")
            connection.commit()

    def _gp_table_columns(
        self, *,
        with_types: bool = True,
    ) -> list[ColumnDef]:
        columns = [_symbol_name_column(with_types=with_types)]
        if len(self.configuration) == 0:
            return columns
        columns.extend(_gene_set_columns(
            self.configuration["gene_sets"], with_types=with_types))
        columns.extend(_gene_score_columns(
            self.configuration["gene_scores"], with_types=with_types))
        columns.extend(_dataset_columns(
            self.configuration["datasets"], with_types=with_types))
        return columns

    def create_gp_table(self) -> None:
        """Create the gene profile table in the DB."""
        self.table = table_("gene_profile")
        self.schema = Schema(
            this=self.table,
            expressions=self._gp_table_columns(),
        )

        query = Create(this=self.schema, kind="TABLE", exists=True)
        with duckdb_connect(f"{self.dbfile}") as connection:
            connection.execute(to_duckdb_transpile(query))

    def insert_gp(
        self,
        gp: GPStatistic,
        connection: duckdb.DuckDBPyConnection | None = None,
    ) -> None:
        """Insert a GP into the DB."""
        insert_map = self._create_insert_map(gp)
        query = insert(
            values([tuple(insert_map.values())]),
            self.table,
            columns=list(insert_map.keys()),
        )
        if connection is not None:
            connection.execute(to_duckdb_transpile(query))
            return

        with duckdb_connect(f"{self.dbfile}") as conn:
            conn.execute(to_duckdb_transpile(query))

    def _create_insert_map(
        self,
        gp: GPStatistic,
    ) -> dict:  # pylint: disable=too-many-locals
        insert_map: dict[str, str | int] = {
            "symbol_name": gp.gene_symbol,
        }
        gs_categories_count = {
            c["category"]: 0
            for c in self.configuration["gene_sets"]
        }
        for gsc in self.configuration["gene_sets"]:
            category = gsc["category"]
            for gene_set in gsc["sets"]:
                collection_id = gene_set["collection_id"]
                gs_id = gene_set["set_id"]
                set_col = f"{collection_id}_{gs_id}"
                if set_col in gp.gene_sets:
                    insert_map[set_col] = 1
                    gs_categories_count[category] += 1
                else:
                    insert_map[set_col] = 0

        for category, count in gs_categories_count.items():
            insert_map[f"{category}_rank"] = count

        for category, scores in gp.gene_scores.items():
            for score_id, score in scores.items():
                insert_map[f"{category}_{score_id}"] = score

        insert_map.update(gp.variant_counts.items())

        return insert_map

    def insert_gps(
        self,
        gps: Iterable[GPStatistic],
    ) -> None:
        """Insert multiple GPStatistics into the DB."""
        with duckdb_connect(f"{self.dbfile}") as connection:
            cols = None
            vals = []
            for gp in gps:
                insert_map = self._create_insert_map(gp)
                if cols is None:
                    cols = list(insert_map.keys())
                vals.append(tuple(insert_map.values()))

            query = insert(
                values(vals),
                self.table,
                columns=cols,
            )

            connection.execute(to_duckdb_transpile(query))
            connection.commit()

    def update_gps_with_values(self, gs_values: dict[str, Any]) -> None:
        """Update gp statistic with values"""
        with duckdb_connect(f"{self.dbfile}") as connection:
            started = time.time()
            for idx, (gs, vals) in enumerate(gs_values.items(), 1):
                query = update(
                    self.table,
                    vals,
                    where=column(
                        "symbol_name",
                        table=self.table.alias_or_name,
                    ).eq(gs),
                )
                connection.execute(to_duckdb_transpile(query))
                if idx % 1000 == 0:
                    elapsed = time.time() - started
                    logger.debug(
                        "updated %s/%s GP statistics in %.2f seconds",
                        idx, len(gs_values), elapsed)
            connection.commit()


def _column_def(
    name: str,
    kind: DataType.Type,
    *,
    with_types: bool,
) -> ColumnDef:
    """Build one quoted column of the gene profile table."""
    return ColumnDef(
        this=f'"{name}"',
        kind=DataType(this=kind) if with_types else None,
    )


def _symbol_name_column(*, with_types: bool) -> ColumnDef:
    """Build the primary key column of the gene profile table."""
    constraints = [ColumnConstraint(kind=PrimaryKeyColumnConstraint())] \
        if with_types else []
    return ColumnDef(
        this="symbol_name",
        kind=DataType(
            this=DataType.Type.VARCHAR,
        ) if with_types else None,
        constraints=constraints,
    )


def _gene_set_columns(
    gene_sets: list[Any], *, with_types: bool,
) -> list[ColumnDef]:
    """Build the rank column and the set columns of each category."""
    columns: list[ColumnDef] = []
    for category in gene_sets:
        columns.append(_column_def(
            f"{category['category']}_rank",
            DataType.Type.INT, with_types=with_types))
        for gene_set in category["sets"]:
            set_id = gene_set["set_id"]
            full_set_id = f"{gene_set['collection_id']}_{set_id}"
            columns.append(_column_def(
                full_set_id, DataType.Type.INT, with_types=with_types))
    return columns


def _gene_score_columns(
    gene_scores: list[Any], *, with_types: bool,
) -> list[ColumnDef]:
    """Build one column for each score of each category."""
    columns: list[ColumnDef] = []
    for category in gene_scores:
        category_name = category["category"]
        columns.extend(
            _column_def(
                f"{category_name}_{score['score_name']}",
                DataType.Type.FLOAT, with_types=with_types)
            for score in category["scores"]
        )
    return columns


def _dataset_columns(
    datasets: dict[str, Any], *, with_types: bool,
) -> list[ColumnDef]:
    """Build the count and the rate column of each dataset statistic."""
    columns: list[ColumnDef] = []
    for dataset_id, config_section in datasets.items():
        for person_set in config_section["person_sets"]:
            set_name = person_set["set_name"]
            for stat in config_section["statistics"]:
                name = f"{dataset_id}_{set_name}_{stat['id']}"
                columns.extend(
                    _column_def(
                        col, DataType.Type.FLOAT, with_types=with_types)
                    for col in (name, f"{name}_rate")
                )
    return columns
