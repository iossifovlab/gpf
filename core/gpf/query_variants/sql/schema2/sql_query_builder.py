from __future__ import annotations

import itertools
import logging
import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Any, cast

from gain.genomic_resources.gene_models.gene_models import (
    GeneModels,
    create_regions_from_genes,
)
from gain.genomic_resources.reference_genome import ReferenceGenome
from gain.utils.regions import Region
from pydantic import BaseModel
from sqlglot import Expression, column, condition, exp, or_, parse_one
from sqlglot.expressions import (
    Condition,
    Select,
    Table,
    replace_placeholders,
    table_,
)
from sqlglot.schema import Schema, ensure_schema

from gpf.parquet.partition_descriptor import PartitionDescriptor
from gpf.pedigrees.families_data import FamiliesData
from gpf.query_variants.attribute_queries import (
    transform_attribute_query_to_function,
    transform_attribute_query_to_sql_expression,
)
from gpf.variants.attributes import Inheritance, Role, Sex, Status, Zygosity
from gpf.variants.core import Allele

logger = logging.getLogger(__name__)


def _check_range_bound(bound: object) -> None:
    """Raise ValueError if a range bound is neither numeric nor None."""
    if bound is None:
        return
    if isinstance(bound, bool) or not isinstance(bound, (int, float)):
        # Report invalid filter inputs consistently as ValueError.
        raise ValueError(  # ruff: ignore[type-check-without-type-error]
            f"invalid range bound: {bound!r}")


_ATTR_NAME_PATTERN = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


# A type describing a schema as expected by the query builders
TableSchema = dict[str, str]
RealAttrFilterType = list[tuple[str, tuple[float | None, float | None]]]
CategoricalAttrFilterType = list[tuple[str, list[str] | list[int] | None]]


# family_variant_table & summary_allele_table are mandatory
# - no separate variants table
@dataclass(frozen=True)
class Db2Layout:
    """Genotype data layout in the database."""

    db: str | None
    study: str
    pedigree: str
    summary: str | None
    family: str | None
    meta: str


@dataclass(frozen=True)
class QueryHeuristics:
    """Heuristics for a query."""

    region_bins: list[str]
    coding_bins: list[str]
    frequency_bins: list[str]
    family_bins: list[str]

    def is_empty(self) -> bool:
        """Check if all heuristics are empty."""
        return len(self.region_bins) == 0 and len(self.coding_bins) == 0 and \
            len(self.frequency_bins) == 0 and len(self.family_bins) == 0


class TagsQuery(BaseModel):
    selected_family_tags: list[str] | None = None
    deselected_family_tags: list[str] | None = None
    tags_or_mode: bool = False


class ZygosityQuery(BaseModel):
    status_zygosity: str | None = None
    parents_zygosity: int | None = None
    children_zygosity: int | None = None
    sex_zygosity: int | None = None


class QueryBuilderBase:
    """Base class for building SQL queries."""

    GENE_REGIONS_HEURISTIC_CUTOFF = 20
    GENE_REGIONS_HEURISTIC_EXTEND = 20000
    REGION_BINS_HEURISTIC_CUTOFF = 20
    FAMILY_BIN_HEURISTIC_CUTOFF = 10

    def __init__(
        self,
        schema: Schema,
        families: FamiliesData,
        partition_descriptor: PartitionDescriptor | None,
        gene_models: GeneModels,
        reference_genome: ReferenceGenome,
    ):
        if gene_models is None:
            raise ValueError("gene_models are required")
        self.gene_models = gene_models

        if reference_genome is None:
            raise ValueError("reference genome isrequired")
        self.reference_genome = reference_genome

        self.families = families
        self.schema = schema
        self.partition_descriptor = partition_descriptor

    def build_gene_regions(
        self, genes: list[str], regions: list[Region] | None,
    ) -> list[Region] | None:
        """Build a list of regions based on genes."""
        assert self.gene_models is not None
        return create_regions_from_genes(
            self.gene_models, genes, regions,
            self.GENE_REGIONS_HEURISTIC_CUTOFF,
            self.GENE_REGIONS_HEURISTIC_EXTEND,
        )

    def calc_coding_bins(
        self,
        effect_types: Sequence[str] | None,
    ) -> list[str]:
        """Calculate applicable coding bins for a query."""
        if self.partition_descriptor is None:
            return []
        if effect_types is None:
            return []

        if "coding_bin" not in self.schema.column_names("summary_table"):
            return []
        assert "coding_bin" in self.schema.column_names("summary_table")
        assert "coding_bin" in self.schema.column_names("family_table")

        assert effect_types is not None
        query_effect_types = set(effect_types)
        intersection = query_effect_types & set(
            self.partition_descriptor.coding_effect_types,
        )

        coding_bins = []
        if intersection == query_effect_types:
            coding_bins.append("1")
        return coding_bins

    def calc_region_bins(
        self, regions: list[Region] | None,
    ) -> list[str]:
        """Calculate applicable region bins for a query."""
        if self.partition_descriptor is None:
            return []
        if not regions or not self.partition_descriptor.has_region_bins():
            return []

        region_bins: set[str] = set()
        for region in regions:
            region_bins.update(
                self.partition_descriptor.region_to_region_bins(
                    region, self.reference_genome.get_all_chrom_lengths(),
                ),
            )
        assert len(region_bins) > 0

        if len(region_bins) > self.REGION_BINS_HEURISTIC_CUTOFF:
            return []
        if not self.partition_descriptor.integer_region_bins:
            return [
                f"'{rb}'"
                for rb in region_bins
            ]
        return list(region_bins)

    @staticmethod
    def check_roles_query_value(roles_query: str, value: int) -> bool:
        """Check if value satisfies a given roles query."""
        matcher = transform_attribute_query_to_function(
            Role, roles_query, complementary_type=Zygosity,
            strip_compounds=True,
        )
        return matcher(value, None)

    @staticmethod
    def check_inheritance_query_value(
        inheritance_query: Sequence[str], value: int,
    ) -> bool:
        """Check if value satisfies a given inheritance query."""
        for query in inheritance_query:
            matcher = transform_attribute_query_to_function(Inheritance, query)
            if not matcher(value):
                return False

        return True

    @staticmethod
    def check_roles_denovo_only(roles_query: str) -> bool:
        """Check if roles query is de novo only."""
        return QueryBuilderBase.check_roles_query_value(
            roles_query,
            Role.prb.value | Role.sib.value) and \
            not QueryBuilderBase.check_roles_query_value(
                roles_query,
                Role.prb.value | Role.sib.value
                | Role.dad.value | Role.mom.value)

    @staticmethod
    def check_inheritance_denovo_only(
        inheritance_query: Sequence[str],
    ) -> bool:
        """Check if inheritance query is de novo only."""
        return not QueryBuilderBase.check_inheritance_query_value(
            inheritance_query,
            Inheritance.mendelian.value) \
            and not QueryBuilderBase.check_inheritance_query_value(
                inheritance_query,
                Inheritance.possible_denovo.value) \
            and not QueryBuilderBase.check_inheritance_query_value(
                inheritance_query,
                Inheritance.possible_omission.value) \
            and not QueryBuilderBase.check_inheritance_query_value(
                inheritance_query,
                Inheritance.missing.value)

    @staticmethod
    def build_variant_types_query(
        variant_types_query: str,
    ) -> Expression:
        """Build a variant types query."""
        col = column("variant_type", table="sa")
        return transform_attribute_query_to_sql_expression(
            Allele.Type, variant_types_query, col, Allele.TYPE_DISPLAY_NAME)

    @staticmethod
    def check_variant_types_value(
        variant_types_query: str, value: int,
    ) -> bool:
        """Check if value satisfies a given variant types query."""
        matcher = transform_attribute_query_to_function(
            Allele.Type, variant_types_query, Allele.TYPE_DISPLAY_NAME)
        return matcher(value)

    def calc_frequency_bins(
        self, *,
        inheritance: Sequence[str] | None = None,
        roles: str | None = None,
        ultra_rare: bool | None = None,
        frequency_filter: RealAttrFilterType | None = None,
    ) -> list[str]:
        """Calculate applicable frequency bins for a query."""
        partition_descriptor = self._frequency_bins_descriptor()
        if partition_descriptor is None:
            return []

        if self._is_denovo_only(roles, inheritance):
            return ["0"]

        if not ultra_rare and frequency_filter is None:
            return []

        frequency_bins = self._frequency_filter_bins(
            frequency_filter, partition_descriptor.rare_boundary)
        if frequency_bins is None:
            return []
        if ultra_rare:
            frequency_bins.add(1)

        return self._frequency_bins_range(frequency_bins)

    def _frequency_bins_descriptor(self) -> PartitionDescriptor | None:
        """Return the partition descriptor if the schema has frequency bins."""
        if self.partition_descriptor is None:
            return None
        if "frequency_bin" not in self.schema.column_names("summary_table"):
            return None
        assert "frequency_bin" in self.schema.column_names("family_table")
        return self.partition_descriptor

    def _is_denovo_only(
        self,
        roles: str | None,
        inheritance: Sequence[str] | None,
    ) -> bool:
        """Check if the roles or the inheritance query is de novo only."""
        if roles and self.check_roles_denovo_only(roles):
            return True
        if not inheritance:
            return False
        return self.check_inheritance_denovo_only(inheritance)

    @staticmethod
    def _frequency_filter_bins(
        frequency_filter: RealAttrFilterType | None,
        rare_boundary: float,
    ) -> set[int] | None:
        """Return the frequency bins of a frequency filter.

        Return None when the filter needs all frequency bins.
        """
        frequency_bins: set[int] = set()
        if frequency_filter is None:
            return frequency_bins
        for freq, (_, right) in frequency_filter:
            if freq != "af_allele_freq":
                continue
            if right is None:
                return None
            if right <= rare_boundary:
                frequency_bins.add(2)
            elif right > rare_boundary:
                return None
        return frequency_bins

    @staticmethod
    def _frequency_bins_range(frequency_bins: set[int]) -> list[str]:
        """Return the frequency bins from 0 up to the largest bin."""
        if not frequency_bins:
            return []
        frequency_bins.add(0)  # always search de Novo variants
        if len(frequency_bins) >= 4:
            return []
        return [str(fb) for fb in range(max(frequency_bins) + 1)]

    def calc_family_bins(
        self,
        family_ids: Iterable[str] | None,
        person_ids: Iterable[str] | None,
    ) -> list[str]:
        """Calculate family bins for a query."""
        if self.partition_descriptor is None:
            return []
        if not self.partition_descriptor.has_family_bins():
            return []
        if "family_bin" not in self.schema.column_names("family_table"):
            return []
        if family_ids is None and person_ids is None:
            return []

        family_bins: set[str] = set()
        if family_ids is not None:
            assert family_ids is not None
            family_ids = set(family_ids)

            family_bins.update(
                str(self.partition_descriptor.make_family_bin(family_id))
                for family_id in family_ids)
        if person_ids is not None:
            assert person_ids is not None
            person_ids = {
                pid for pid in person_ids
                if pid in self.families.persons_by_person_id
            }
            family_ids = {
                self.families.persons_by_person_id[person_id][0].family_id
                for person_id in person_ids
            }
            family_bins.update(
                str(self.partition_descriptor.make_family_bin(family_id))
                for family_id in family_ids)

        cutoff = min(
            self.FAMILY_BIN_HEURISTIC_CUTOFF,
            self.partition_descriptor.family_bin_size // 2,
        )
        if len(family_bins) >= cutoff:
            return []
        return list(family_bins)

    def all_region_bins(self) -> list[str]:
        """Return all region bins."""
        if self.partition_descriptor is None:
            return []
        if not self.partition_descriptor.has_region_bins():
            return []
        chrom_lens = dict(self.reference_genome.get_all_chrom_lengths())
        all_region_bins = self.partition_descriptor.make_all_region_bins(
            chrom_lens,
        )
        if not self.partition_descriptor.integer_region_bins:
            all_region_bins = [
                f"'{rb}'"
                for rb in all_region_bins
            ]
        return all_region_bins

    def calc_heuristics(
        self, *,
        regions: list[Region] | None = None,
        genes: list[str] | None = None,
        effect_types: list[str] | None = None,
        inheritance: Sequence[str] | None = None,
        roles: str | None = None,
        ultra_rare: bool | None = None,
        frequency_filter: RealAttrFilterType | None = None,
        family_ids: Iterable[str] | None = None,
        person_ids: Iterable[str] | None = None,
    ) -> QueryHeuristics:
        """Calculate heuristic bins for a query."""
        heuristics_region_bins = []
        if genes is not None:
            regions = self.build_gene_regions(genes, regions)
        region_bins = self.calc_region_bins(regions)
        if region_bins:
            heuristics_region_bins = region_bins

        heuristics_coding_bins = []
        coding_bins = self.calc_coding_bins(effect_types)
        if coding_bins:
            heuristics_coding_bins = coding_bins

        heuristics_frequency_bins = []
        frequency_bins = self.calc_frequency_bins(
            inheritance=inheritance,
            roles=roles,
            ultra_rare=ultra_rare,
            frequency_filter=frequency_filter,
        )
        if frequency_bins:
            heuristics_frequency_bins = frequency_bins

        heuristics_family_bins = []
        family_bins = self.calc_family_bins(family_ids, person_ids)
        if family_bins:
            heuristics_family_bins = family_bins

        return QueryHeuristics(
            region_bins=heuristics_region_bins,
            coding_bins=heuristics_coding_bins,
            frequency_bins=heuristics_frequency_bins,
            family_bins=heuristics_family_bins,
        )

    def split_heuristics(
        self, heuristics: QueryHeuristics,
    ) -> list[QueryHeuristics]:
        return [
            QueryHeuristics(
                region_bins=[f"{rb}"],
                coding_bins=heuristics.coding_bins,
                frequency_bins=heuristics.frequency_bins,
                family_bins=heuristics.family_bins,
            )
            for rb in self.all_region_bins()
        ]

    def calc_batched_heuristics(
        self, heuristics: QueryHeuristics,
    ) -> list[QueryHeuristics]:
        """Calculate heuristics batches for a query."""

        if heuristics.region_bins or self.partition_descriptor is None or \
                not self.partition_descriptor.has_region_bins():
            return [heuristics]

        if self._is_rare_coding(heuristics):
            if len(heuristics.family_bins) > 0:
                return [heuristics]
            return self.split_heuristics(heuristics)

        if self._is_single_batch(heuristics):
            return [heuristics]

        return self.split_heuristics(heuristics)

    @staticmethod
    def _is_rare_coding(heuristics: QueryHeuristics) -> bool:
        """Check if the heuristics select the rare coding bins."""
        coding_bin = "1"
        rare_bin = "2"
        return bool(
            heuristics.coding_bins
            and heuristics.frequency_bins
            and coding_bin in heuristics.coding_bins
            and rare_bin in heuristics.frequency_bins,
        )

    @staticmethod
    def _is_single_batch(heuristics: QueryHeuristics) -> bool:
        """Check if the coding and frequency bins need a single batch."""
        if heuristics.coding_bins and heuristics.frequency_bins:
            # single batch if we search for rare coding variants
            noncoding_bin = "0"
            common_bin = "3"
            if noncoding_bin not in heuristics.coding_bins and \
                    common_bin not in heuristics.frequency_bins:
                return True

        if heuristics.frequency_bins:
            # single batch if we dont search for rare and common variants
            rare_and_common_bins = {"1", "2", "3"}
            if not rare_and_common_bins & set(heuristics.frequency_bins):
                return True
        return False

    @staticmethod
    def build_schema(
        summary_schema: dict[str, str],
        family_schema: dict[str, str],
        pedigree_schema: dict[str, str],
    ) -> Schema:
        return ensure_schema(
            {
                "summary_table": summary_schema,
                "family_table": family_schema,
                "pedigree_table": pedigree_schema,
            },
        )


class SqlQueryBuilder(QueryBuilderBase):
    # pylint: disable=too-many-public-methods
    """Build SQL queries using sqlglot."""

    def __init__(
        self,
        db_layout: Db2Layout, *,
        schema: Schema,
        partition_descriptor: PartitionDescriptor | None,
        families: FamiliesData,
        gene_models: GeneModels,
        reference_genome: ReferenceGenome,
    ):
        super().__init__(
            schema=schema,
            families=families,
            partition_descriptor=partition_descriptor,
            gene_models=gene_models,
            reference_genome=reference_genome,
        )
        self.db_layout = db_layout

    @staticmethod
    def build(
        db_layout: Db2Layout, *,
        pedigree_schema: dict[str, str],
        summary_schema: dict[str, str],
        family_schema: dict[str, str],
        partition_descriptor: PartitionDescriptor | None,
        families: FamiliesData,
        gene_models: GeneModels,
        reference_genome: ReferenceGenome,
    ) -> SqlQueryBuilder:
        """Return a new instance of the builder."""
        schema = ensure_schema(
            {
                "summary_table": summary_schema,
                "family_table": family_schema,
                "pedigree_table": pedigree_schema,
            },
        )
        return SqlQueryBuilder(
            db_layout=db_layout,
            schema=schema,
            partition_descriptor=partition_descriptor,
            families=families,
            gene_models=gene_models,
            reference_genome=reference_genome,
        )

    @staticmethod
    def _string_literal(value: str) -> str:
        """Return the value as a quoted SQL string literal."""
        escaped = value.replace("'", "''")
        return f"'{escaped}'"

    @staticmethod
    def genes(genes: list[str]) -> Condition:
        """Create genes condition."""
        if len(genes) == 0:
            return condition("eg.effect_gene_symbols IS NULL")
        if len(genes) == 1:
            gene = SqlQueryBuilder._string_literal(genes[0])
            return condition(f"eg.effect_gene_symbols = {gene}")
        gene_set = ",".join(
            SqlQueryBuilder._string_literal(g) for g in genes)
        return condition(f"eg.effect_gene_symbols in ({gene_set})")

    @staticmethod
    def effect_types(effect_types: list[str]) -> Condition:
        """Create effect types condition."""
        if len(effect_types) == 0:
            return condition("eg.effect_types IS NULL")
        effect_set = ",".join(
            SqlQueryBuilder._string_literal(et) for et in effect_types)
        return condition(f"eg.effect_types in ({effect_set})")

    @staticmethod
    def summary_base() -> Select:
        """Create summary base query."""
        return exp.select("*").from_("summary_table as sa")

    @staticmethod
    def family_base() -> Select:
        return exp.select("*").from_("family_table as fa")

    def summary_variants(
        self,
        summary: Select,
    ) -> Select:
        """Construct summary variants query."""
        return self._append_cte(
            target=Select(),
            source=summary,
            alias="summary",
        ).select(
                "sa.bucket_index", "sa.summary_index", "sa.allele_index",
                "sa.summary_variant_data",
            ).from_(
                "summary as sa",
            )

    @staticmethod
    def _append_cte(
        target: Select,
        source: Select,
        alias: str,
    ) -> Select:
        if source.ctes:
            for cte in source.ctes:
                target = target.with_(
                    cte.alias, as_=cte.this,
                )
        else:
            target = target.with_(
                alias, as_=source,
            )
        return target

    def family_variants(
        self,
        summary: Select,
        family: Select,
    ) -> Select:
        """Construct family variants query."""
        query = self._append_cte(
            Select(),
            summary,
            "summary",
        )
        on_clause = (
            "sa.bucket_index = fa.bucket_index "
            "and sa.summary_index = fa.summary_index "
            "and sa.allele_index = fa.allele_index"
        )
        if "sj_index" in self.schema.column_names("family_table"):
            assert "sj_index" in self.schema.column_names("summary_table")
            on_clause = "sa.sj_index = fa.sj_index"

        return self._append_cte(
            query,
            family,
            "family",
        ).select(
            "fa.bucket_index", "fa.summary_index", "fa.family_index",
            "sa.allele_index",
            "sa.summary_variant_data",
            "fa.family_variant_data",
        ).from_(
            "summary as sa",
        ).join(
            "family as fa",
            on=on_clause,
        )

    @staticmethod
    def _region_to_condition(reg: Region) -> Condition:
        chrom = SqlQueryBuilder._string_literal(reg.chrom)
        if reg.start is None and reg.stop is None:
            return condition(f":chromosome = {chrom}")

        if reg.start is None:
            assert reg.stop is not None
            return condition(
                f":chromosome = {chrom}"
                f" AND NOT ( "
                f":position > {reg.stop} )",
            )
        if reg.stop is None:
            assert reg.start is not None
            return condition(
                f":chromosome = {chrom}"
                f" AND ( "
                f"COALESCE(:end_position, :position) > {reg.start} )",
            )

        assert reg.stop is not None
        assert reg.start is not None

        return condition(
            f":chromosome = {chrom}"
            f" AND NOT ( "
            f"COALESCE(:end_position, :position) < {reg.start} OR "
            f":position > {reg.stop} )",
        )

    @staticmethod
    def regions(regions: list[Region]) -> Condition:
        """Create regions condition."""
        if len(regions) == 0:
            return condition("1 = 0")

        result = SqlQueryBuilder._region_to_condition(regions[0])
        if len(regions) == 1:
            return result

        assert len(regions) > 0
        for reg in regions[1:]:
            result = or_(
                result,
                SqlQueryBuilder._region_to_condition(reg),
            )

        return result

    @staticmethod
    def _check_attr_name(attr: str) -> None:
        """Raise ValueError if the attribute name is not an identifier."""
        if not isinstance(attr, str) or \
                _ATTR_NAME_PATTERN.fullmatch(attr) is None:
            raise ValueError(f"invalid attribute name: {attr!r}")

    @staticmethod
    def _real_attr_filter(
        attr: str,
        value_range: tuple[float | None, float | None], *,
        is_frequency: bool = False,
    ) -> Condition:
        """Create real attribute condition."""
        SqlQueryBuilder._check_attr_name(attr)
        left, right = value_range
        _check_range_bound(left)
        _check_range_bound(right)

        if left is None and right is None:
            if is_frequency:
                return condition("1 = 1")
            return condition(f"sa.{attr} IS NOT NULL")

        if left is None:
            assert right is not None
            if is_frequency:
                return condition(
                    f"sa.{attr} <= {right} OR sa.{attr} IS NULL",
                )
            return condition(f"sa.{attr} <= {right}")

        if right is None:
            assert left is not None
            return condition(f"sa.{attr} >= {left}")

        return condition(
            f"sa.{attr} >= {left} AND sa.{attr} <= {right}",
        )

    @staticmethod
    def frequency(
        real_attrs: RealAttrFilterType,
    ) -> Condition:
        """Build frequencies filter where condition."""
        assert len(real_attrs) > 0
        conditions = [
            SqlQueryBuilder._real_attr_filter(
                attr, value_range,
                is_frequency=True,
            )
            for attr, value_range in real_attrs
        ]
        if len(conditions) == 1:
            return conditions[0]
        result = conditions[0]
        for cond in conditions[1:]:
            result = result.and_(cond)
        return result

    @staticmethod
    def real_attr(
        real_attrs: RealAttrFilterType,
    ) -> Condition:
        """Build real attributes filter where condition."""
        assert len(real_attrs) > 0
        conditions = [
            SqlQueryBuilder._real_attr_filter(
                attr, value_range,
                is_frequency=False,
            )
            for attr, value_range in real_attrs
        ]
        if len(conditions) == 1:
            return conditions[0]
        result = conditions[0]
        for cond in conditions[1:]:
            result = result.and_(cond)
        return result

    @staticmethod
    def _categorical_attr_filter(
        attr: str,
        values: list[str] | list[int] | None,
    ) -> Condition:
        """Create a condition for a categorical attribute.

        Non-empty lists must contain all strings or all integers.
        Booleans are invalid.
        None matches a missing or null attribute, which SQL treats alike.
        An empty list matches a present, non-null attribute.
        """
        SqlQueryBuilder._check_attr_name(attr)
        if values is None:
            return condition(f"sa.{attr} IS NULL")

        if len(values) == 0:
            return condition(f"sa.{attr} IS NOT NULL")

        if all(isinstance(v, str) for v in values):
            return condition(" OR ".join(
                f"sa.{attr} = {SqlQueryBuilder._string_literal(cast(str, v))}"
                for v in values))

        if all(isinstance(v, int) and not isinstance(v, bool) for v in values):
            return condition(" OR ".join(f"sa.{attr} = {v}" for v in values))
        raise TypeError(f"values must be all str or all int: {values}")

    @staticmethod
    def categorical_attr(
        categorical_attrs: CategoricalAttrFilterType,
    ) -> Condition:
        """Build real attributes filter where condition."""
        assert len(categorical_attrs) > 0
        conditions = list(itertools.starmap(
            SqlQueryBuilder._categorical_attr_filter,
            categorical_attrs,
        ))
        if len(conditions) == 1:
            return conditions[0]
        result = conditions[0]
        for cond in conditions[1:]:
            result = result.and_(cond)
        return result

    @staticmethod
    def ultra_rare() -> Condition:
        return SqlQueryBuilder._real_attr_filter(
            "af_allele_count", (None, 1),
            is_frequency=True)

    def summary_query(
        self, *,
        regions: list[Region] | None = None,
        genes: list[str] | None = None,
        effect_types: list[str] | None = None,
        variant_type: str | None = None,
        real_attr_filter: RealAttrFilterType | None = None,
        categorical_attr_filter: CategoricalAttrFilterType | None = None,
        ultra_rare: bool | None = None,
        frequency_filter: RealAttrFilterType | None = None,
        return_reference: bool | None = None,
        return_unknown: bool | None = None,
    ) -> Select:
        """Build a summary variant query."""
        query = self.summary_base()
        if genes is not None:
            regions = self.build_gene_regions(genes, regions)
        if regions is not None:
            clause = self.regions(regions)
            query = query.where(replace_placeholders(
                clause,
                chromosome=exp.to_column("sa.chromosome"),
                position=exp.to_column("sa.position"),
                end_position=exp.to_column("sa.end_position"),
            ))
        query = self._summary_attr_filters(
            query,
            real_attr_filter=real_attr_filter,
            categorical_attr_filter=categorical_attr_filter,
            frequency_filter=frequency_filter,
            ultra_rare=ultra_rare,
        )
        if variant_type is not None:
            query = query.where(self.build_variant_types_query(variant_type))
        if not return_reference and not return_unknown:
            query = query.where("sa.allele_index > 0")

        if genes is not None or effect_types is not None:
            query = SqlQueryBuilder._summary_effects_query(
                query, genes=genes, effect_types=effect_types)
        return query

    def _summary_attr_filters(
        self, query: Select, *,
        real_attr_filter: RealAttrFilterType | None,
        categorical_attr_filter: CategoricalAttrFilterType | None,
        frequency_filter: RealAttrFilterType | None,
        ultra_rare: bool | None,
    ) -> Select:
        """Add the attribute filters of a summary variant query."""
        if real_attr_filter:
            clause = self.real_attr(real_attr_filter)
            query = query.where(clause)

        if categorical_attr_filter:
            clause = self.categorical_attr(categorical_attr_filter)
            query = query.where(clause)
        if frequency_filter:
            clause = self.frequency(frequency_filter)
            query = query.where(clause)
        if ultra_rare is not None and ultra_rare:
            clause = self.ultra_rare()
            query = query.where(clause)
        return query

    @staticmethod
    def _summary_effects_query(
        query: Select, *,
        genes: list[str] | None,
        effect_types: list[str] | None,
    ) -> Select:
        """Wrap a summary variant query in the effect CTEs."""
        summary_effects = parse_one(
            "select *, unnest(sa.effect_gene) as eg "
            "from summary_base as sa",
        )
        summary = exp.select(
            "*",
        ).from_(
            "summary_effects",
        )
        if genes is not None:
            summary = summary.where(
                SqlQueryBuilder.genes(genes))
        if effect_types is not None:
            summary = summary.where(
                SqlQueryBuilder.effect_types(effect_types))
        return Select().with_(
            "summary_base", as_=query,
        ).with_(
            "summary_effects", as_=summary_effects,
        ).with_(
            "summary", as_=summary,
        ).select("*").from_("summary")

    @staticmethod
    def roles(roles_query: str) -> Expression:
        """
        Construct a roles query condition.

        Can match for zygosity in roles with a precalculated mask.
        """
        col = column("allele_in_roles", table="fa")
        zyg_col = column("zygosity_in_roles", table="fa")
        return transform_attribute_query_to_sql_expression(
            Role, roles_query, col,
            complementary_type=Zygosity,
            complementary_column=zyg_col,
        )

    @staticmethod
    def sexes(sexes_query: str) -> Expression:
        """
        Construct a sexes query condition.

        Can match for zygosity in sexes with a precalculated mask.
        """
        col = column("allele_in_sexes", table="fa")
        zyg_col = column("zygosity_in_sexes", table="fa")
        return transform_attribute_query_to_sql_expression(
            Sex, sexes_query, col, aliases=Sex.aliases(),
            complementary_type=Zygosity,
            complementary_column=zyg_col,
        )

    @staticmethod
    def statuses(statuses_query: str) -> Expression:
        col = column("allele_in_statuses", table="fa")
        zyg_col = column("zygosity_in_status", table="fa")

        return transform_attribute_query_to_sql_expression(
            Status, statuses_query, col,
            complementary_type=Zygosity,
            complementary_column=zyg_col,
        )

    @staticmethod
    def inheritance(
        inheritance_query: str | Sequence[str],
    ) -> Expression:
        """Build inheritance filter."""
        if isinstance(inheritance_query, str):
            inheritance_query = [inheritance_query]

        col = column("inheritance_in_members", table="fa")
        output = None
        for query in inheritance_query:
            current_expression = transform_attribute_query_to_sql_expression(
                Inheritance, query, col)
            if output is None:
                output = current_expression
            else:
                output = output.and_(current_expression)

        assert output is not None

        return output

    @staticmethod
    def family_ids(
        family_ids: Sequence[str],
    ) -> Condition:
        """Create family IDs filter."""
        if not family_ids:
            return condition("fa.family_id IS NULL")
        if len(family_ids) == 1:
            fid = SqlQueryBuilder._string_literal(next(iter(family_ids)))
            return condition(f"fa.family_id = {fid}")
        fids = [SqlQueryBuilder._string_literal(fid) for fid in family_ids]
        return condition(f"fa.family_id IN ({', '.join(fids)})")

    @staticmethod
    def person_ids(
        person_ids: Sequence[str],
    ) -> Condition:
        """Create person IDs filter."""
        if not person_ids:
            return condition("fa.aim IS NULL")
        if len(person_ids) == 1:
            pid = SqlQueryBuilder._string_literal(next(iter(person_ids)))
            return condition(f"fa.aim = {pid}")
        pids = [SqlQueryBuilder._string_literal(pid) for pid in person_ids]
        return condition(f"fa.aim IN ({', '.join(pids)})")

    @staticmethod
    def resolve_tags(
        tags_query: TagsQuery, pedigree_table: Table,
    ) -> Expression | None:
        """Resolve tags query to an expression to use as a condition."""
        pedigree_tags: Condition | None = None
        if tags_query.selected_family_tags is not None:
            for tag in tags_query.selected_family_tags:
                comparison = column(
                    tag, pedigree_table.alias_or_name).eq("True")
                if pedigree_tags is None:
                    pedigree_tags = comparison
                else:
                    if tags_query.tags_or_mode:
                        pedigree_tags = pedigree_tags.or_(comparison)
                    else:
                        pedigree_tags = pedigree_tags.and_(comparison)
        if tags_query.deselected_family_tags is not None:
            for tag in tags_query.deselected_family_tags:
                comparison = column(
                    tag, pedigree_table.alias_or_name).eq("False")
                if pedigree_tags is None:
                    pedigree_tags = comparison
                else:
                    if tags_query.tags_or_mode:
                        pedigree_tags = pedigree_tags.or_(comparison)
                    else:
                        pedigree_tags = pedigree_tags.and_(comparison)
        return pedigree_tags

    def _family_attribute_filters(
        self,
        query: Select, *,
        inheritance: str | Sequence[str] | None,
        roles: str | None,
        sexes: str | None,
        affected_statuses: str | None,
    ) -> Select:
        """Add the roles, inheritance, sexes and statuses filters."""
        if roles is not None:
            query = query.where(self.roles(roles))
        if inheritance is not None:
            query = query.where(self.inheritance(inheritance))
        if sexes is not None:
            query = query.where(self.sexes(sexes))
        if affected_statuses is not None:
            query = query.where(self.statuses(affected_statuses))
        return query

    def _resolve_family_and_person_ids(
        self,
        family_ids: Sequence[str] | None,
        person_ids: Sequence[str] | None,
    ) -> tuple[Sequence[str] | None, Sequence[str] | None]:
        """Restrict the family IDs to the families of the known persons."""
        if person_ids is None:
            return family_ids, person_ids
        persons = self.families.persons_by_person_id
        person_ids = [pid for pid in person_ids if pid in persons]
        fids = {persons[pid][0].family_id for pid in person_ids}
        if family_ids is not None:
            fids &= set(family_ids)
        return list(fids), person_ids

    @staticmethod
    def _tags_ctes(
        pedigree_table: Table,
        pedigree_tags: Expression,
    ) -> list[tuple[str, Select]]:
        """Build the CTEs that keep the families with matching tags."""
        tagged_families_query = exp.select("family_id").from_(
            pedigree_table,
        ).where(
            pedigree_tags,
        )
        filtered_by_tags_query = exp.select(
            "family_base.*",
        ).from_("family_base").join(
            "tagged",
            on=(
                column("family_id", "family_base").eq(
                    column("family_id", "tagged"),
                )
            ),
        )
        return [
            ("tagged", tagged_families_query),
            ("filtered_by_tags", filtered_by_tags_query),
        ]

    @staticmethod
    def _person_ctes(
        person_ids: Sequence[str],
        base_table: str,
    ) -> list[tuple[str, Select]]:
        """Build the CTEs that keep the alleles of the selected persons."""
        family_members = cast(Select, parse_one(
            "select *, unnest(fa.allele_in_members) as aim "  # ruff: ignore[hardcoded-sql-expression]
            f"from {base_table} as fa",
        ))
        filtered_members = exp.select(
            "*",
        ).from_(
            "family_members as fa",
        ).where(
            SqlQueryBuilder.person_ids(person_ids),
        )
        return [
            ("family_members", family_members),
            ("filtered_members", filtered_members),
        ]

    @staticmethod
    def _family_ctes_query(
        ctes: list[tuple[str, Select]],
    ) -> Select:
        """Build the family query from its CTEs."""
        if len(ctes) == 1:
            return ctes[0][1]
        ctes[-1] = ("family", ctes[-1][1])
        query = Select()
        for name, cte_query in ctes:
            query = SqlQueryBuilder._append_cte(query, cte_query, name)
        return query.select("*").from_("family")

    def family_query(
        self, *,
        family_ids: Sequence[str] | None = None,
        person_ids: Sequence[str] | None = None,
        inheritance: str | Sequence[str] | None = None,
        roles: str | None = None,
        sexes: str | None = None,
        affected_statuses: str | None = None,
        tags_query: TagsQuery | None = None,
    ) -> Select:
        """Build a family subclause query."""
        if tags_query is None:
            tags_query = TagsQuery()

        query = self._family_attribute_filters(
            self.family_base(),
            inheritance=inheritance,
            roles=roles,
            sexes=sexes,
            affected_statuses=affected_statuses,
        )

        if family_ids is not None or person_ids is not None:
            family_ids, person_ids = self._resolve_family_and_person_ids(
                family_ids, person_ids)
            assert family_ids is not None
            query = query.where(self.family_ids(family_ids))

        pedigree_table = table_("pedigree_table", alias="ped")
        pedigree_tags = self.resolve_tags(tags_query, pedigree_table)

        base_table = "family_base"
        ctes: list[tuple[str, Select]] = [("family_base", query)]
        if pedigree_tags is not None:
            ctes.extend(self._tags_ctes(pedigree_table, pedigree_tags))
            base_table = "filtered_by_tags"
        if person_ids is not None:
            ctes.extend(self._person_ctes(person_ids, base_table))

        return self._family_ctes_query(ctes)

    @staticmethod
    def _heuristic_bins(
        table: str,
        heuristic: str,
        bins: list[str],
    ) -> Condition:
        assert len(bins) > 0
        if len(bins) == 1:
            return condition(f"{table}.{heuristic} = {bins[0]}")
        return condition(
            f"{table}.{heuristic} IN ({', '.join(bins)})")

    @staticmethod
    def region_bins(table: str, region_bins: list[str]) -> Condition:
        """Create region bins condition."""
        return SqlQueryBuilder._heuristic_bins(
            table, "region_bin", region_bins)

    @staticmethod
    def frequency_bins(table: str, frequency_bins: list[str]) -> Condition:
        """Create frequency bins condition."""
        return SqlQueryBuilder._heuristic_bins(
            table, "frequency_bin", frequency_bins)

    @staticmethod
    def coding_bins(table: str, coding_bins: list[str]) -> Condition:
        """Create coding bins condition."""
        return SqlQueryBuilder._heuristic_bins(
            table, "coding_bin", coding_bins)

    @staticmethod
    def family_bins(table: str, family_bins: list[str]) -> Condition:
        """Create family bins condition."""
        return SqlQueryBuilder._heuristic_bins(
            table, "family_bin", family_bins)

    def apply_summary_heuristics(
        self,
        query: Select,
        heuristics: QueryHeuristics | None,
        table: str = "sa",
    ) -> Select:
        """Apply heuristics to the summary query."""
        if heuristics is None or heuristics.is_empty():
            return query
        base_query = cast(
            Select,
            query.ctes[0].this if query.ctes else query,
        )

        if heuristics.region_bins:
            base_query = base_query.where(
                self.region_bins(table, heuristics.region_bins))

        if heuristics.frequency_bins:
            base_query = base_query.where(
                self.frequency_bins(table, heuristics.frequency_bins))
        if heuristics.coding_bins:
            base_query = base_query.where(
                self.coding_bins(table, heuristics.coding_bins))
        if not query.ctes:
            return base_query

        result = query.copy()
        result.ctes[0].args["this"] = base_query
        return result

    def apply_family_heuristics(
        self,
        query: Select,
        heuristics: QueryHeuristics | None,
    ) -> Select:
        """Apply heuristics to the family query."""
        if heuristics is None or heuristics.is_empty():
            return query

        query = self.apply_summary_heuristics(query, heuristics, table="fa")
        if heuristics.family_bins:
            query = query.where(
                self.family_bins("fa", heuristics.family_bins))
        return query

    def build_summary_variants_query(
        self, *,
        regions: list[Region] | None = None,
        genes: list[str] | None = None,
        effect_types: list[str] | None = None,
        variant_type: str | None = None,
        real_attr_filter: RealAttrFilterType | None = None,
        categorical_attr_filter: CategoricalAttrFilterType | None = None,
        ultra_rare: bool | None = None,
        frequency_filter: RealAttrFilterType | None = None,
        return_reference: bool | None = None,
        return_unknown: bool | None = None,
        limit: int | None = None,
        **_kwargs: Any,
    ) -> list[str]:
        """Build a query for summary variants."""
        squery = self.summary_query(
            regions=regions,
            genes=genes,
            effect_types=effect_types,
            variant_type=variant_type,
            real_attr_filter=real_attr_filter,
            categorical_attr_filter=categorical_attr_filter,
            ultra_rare=ultra_rare,
            frequency_filter=frequency_filter,
            return_reference=return_reference,
            return_unknown=return_unknown,
        )
        heuristics = self.calc_heuristics(
            regions=regions,
            genes=genes,
            effect_types=effect_types,
            ultra_rare=ultra_rare,
            frequency_filter=frequency_filter,
        )
        batched_heuristics = self.calc_batched_heuristics(heuristics)
        result = []

        for heuristics in batched_heuristics:
            query = self.summary_variants(
                summary=self.apply_summary_heuristics(squery, heuristics),
            )
            # A later batch can fill the output limit even if the SQL cap
            # hides distinct summaries in an earlier batch.
            if limit is not None and len(batched_heuristics) == 1:
                query = query.limit(limit)
            query = self.replace_tables(query)
            result.append(query.sql())

        return result

    def replace_tables(self, query: Select) -> Select:
        """Replace table names in the query."""
        if self.db_layout.summary is None:
            assert self.db_layout.family is None
            return exp.replace_tables(
                query,
                {
                    "pedigree_table": self.db_layout.pedigree,
                },
            )
        assert self.db_layout.summary is not None
        assert self.db_layout.family is not None

        if self.db_layout.db is None:
            return exp.replace_tables(
                query,
                {
                    "summary_table": self.db_layout.summary,
                    "family_table": self.db_layout.family,
                    "pedigree_table": self.db_layout.pedigree,
                },
            )
        db = self.db_layout.db
        assert db is not None
        return exp.replace_tables(
            query,
            {
                "summary_table": f"{db}.{self.db_layout.summary}",
                "family_table": f"{db}.{self.db_layout.family}",
                "pedigree_table": f"{db}.{self.db_layout.pedigree}",
            },
        )

    def build_family_variants_query(  # pylint: disable=too-many-arguments
        self, *,
        regions: list[Region] | None = None,
        genes: list[str] | None = None,
        effect_types: list[str] | None = None,
        family_ids: Sequence[str] | None = None,
        person_ids: Sequence[str] | None = None,
        inheritance: Sequence[str] | None = None,
        roles: str | None = None,
        sexes: str | None = None,
        affected_statuses: str | None = None,
        variant_type: str | None = None,
        real_attr_filter: RealAttrFilterType | None = None,
        categorical_attr_filter: CategoricalAttrFilterType | None = None,
        ultra_rare: bool | None = None,
        frequency_filter: RealAttrFilterType | None = None,
        return_reference: bool | None = None,
        return_unknown: bool | None = None,
        limit: int | None = None,
        tags_query: TagsQuery | None = None,
    ) -> list[str]:
        """Build a query for family variants."""

        squery = self.summary_query(
            regions=regions,
            genes=genes,
            effect_types=effect_types,
            variant_type=variant_type,
            real_attr_filter=real_attr_filter,
            categorical_attr_filter=categorical_attr_filter,
            ultra_rare=ultra_rare,
            frequency_filter=frequency_filter,
            return_reference=return_reference,
            return_unknown=return_unknown,
        )

        fquery = self.family_query(
            family_ids=family_ids,
            person_ids=person_ids,
            inheritance=inheritance,
            roles=roles,
            sexes=sexes,
            affected_statuses=affected_statuses,
            tags_query=tags_query,
        )

        heuristics = self.calc_heuristics(
            regions=regions,
            genes=genes,
            effect_types=effect_types,
            inheritance=inheritance,
            roles=roles,
            ultra_rare=ultra_rare,
            frequency_filter=frequency_filter,
            family_ids=family_ids,
        )

        batched_heuristics = self.calc_batched_heuristics(heuristics)
        result = []
        for heuristics in batched_heuristics:
            query = self.family_variants(
                summary=self.apply_summary_heuristics(squery, heuristics),
                family=self.apply_family_heuristics(fquery, heuristics),
            )
            if limit is not None:
                query = query.limit(limit)
            query = self.replace_tables(query)

            result.append(query.sql())
        return result
