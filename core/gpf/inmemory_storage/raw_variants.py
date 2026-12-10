import abc
import logging
import math
import queue
from collections.abc import Callable, Iterator, Mapping, Sequence
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from functools import reduce
from numbers import Integral, Real
from typing import Any, cast

import numpy as np
from gain.utils.regions import Region

from gpf.pedigrees.families_data import FamiliesData
from gpf.query_variants.attribute_queries import (
    Matcher,
    transform_attribute_query_to_function,
)
from gpf.query_variants.base_query_variants import (
    QueryVariantsBase,
)
from gpf.query_variants.query_runners import QueryRunner
from gpf.query_variants.sql.schema2.sql_query_builder import (
    CategoricalAttrFilterType,
    TagsQuery,
)
from gpf.variants.attributes import Inheritance, Role, Sex, Status, Zygosity
from gpf.variants.core import Allele
from gpf.variants.family_variant import FamilyAllele, FamilyVariant
from gpf.variants.variant import SummaryAllele, SummaryVariant

RealAttrFilterType = list[tuple[str, tuple[float | None, float | None]]]
_SUMMARY_COLUMN_PROPERTIES = frozenset({
    "allele_index",
    "chromosome",
    "end_position",
    "position",
    "reference",
    "summary_index",
    "transmission_type",
    "variant_type",
})
logger = logging.getLogger(__name__)


def _is_null(value: Any) -> bool:
    """Return True for None and for a NaN number."""
    return value is None or (isinstance(value, Real) and math.isnan(value))


def _parse_categorical_integer(value: str) -> Decimal | int:
    value = value.strip()
    if value.lower().startswith(("0x", "0b")):
        return int(value, 0)
    return Decimal(value).to_integral_value(rounding=ROUND_HALF_UP)


def _matches_categorical_value(
    value: Any, selection: str | int, column_type: str | None,
) -> bool:
    try:
        if column_type is None:
            if isinstance(value, Integral) and not isinstance(value, bool):
                column_type = "int"
            elif isinstance(value, Real) and not isinstance(value, bool):
                column_type = "float"
        if column_type in ("int", "int8", "int32", "int64"):
            target = (
                _parse_categorical_integer(selection)
                if isinstance(selection, str) else selection
            )
            # Arrow truncates numeric values when it writes integer columns.
            return int(value) == target
        if column_type == "float":
            with np.errstate(over="ignore"):
                return bool(np.float32(value) == np.float32(selection))
        if isinstance(value, str) and isinstance(selection, int):
            return _parse_categorical_integer(value) == selection
        return bool(value == selection)
    except (InvalidOperation, OverflowError, TypeError, ValueError):
        return False


class RawVariantsQueryRunner(QueryRunner):
    """Run a variant iterator as a query."""

    def __init__(
        self, variants_iterator: Iterator[Any],
        deserializer: Callable | None = None,
    ) -> None:
        super().__init__(deserializer=deserializer)
        self.variants_iterator = variants_iterator
        assert self.variants_iterator is not None

    def run(self) -> None:
        assert self._result_queue is not None
        try:
            if self.is_closed():
                return

            self._put_rows_in_result_queue()

        except StopIteration:
            logger.debug("variants iterator done")

        except BaseException as ex:  # pylint: disable=broad-except
            logger.exception("exception in runner run")
            self.put_value_in_result_queue(ex)

        finally:
            self.close()

        with self._status_lock:
            self._done = True
        logger.debug("raw variants query runner done")

    def _put_rows_in_result_queue(self) -> None:
        """Put the deserialized rows of the iterator in the result queue.

        The method raises the StopIteration of the iterator to `run`. It is
        a plain method and not a generator, because a generator turns
        StopIteration into RuntimeError.
        """
        while True:
            row = next(self.variants_iterator)
            if row is None:
                break
            val = self.deserializer(row)
            if val is None:
                continue

            while True:
                try:
                    self.put_value_in_result_queue(val)
                    break
                except queue.Full:
                    if self.is_closed():
                        break

            if self.is_closed():
                break


class RawFamilyVariants(abc.ABC):
    """Base class that stores a reference to the families data."""

    def __init__(
        self, families: FamiliesData,
        categorical_column_types: Mapping[str, str] | None = None,
    ) -> None:
        self.families = families
        self._categorical_column_types = categorical_column_types

    @abc.abstractmethod
    def full_variants_iterator(
        self, **kwargs: Any,
    ) -> Iterator[tuple[SummaryVariant, list[FamilyVariant]]]:
        pass

    def family_variants_iterator(
            self, **kwargs: Any) -> Iterator[FamilyVariant]:
        for _, variants in self.full_variants_iterator(**kwargs):
            yield from variants

    def summary_variants_iterator(
            self, **kwargs: Any) -> Iterator[SummaryVariant]:
        """Create a generator to iterate over summary variants."""
        for sv, _ in self.full_variants_iterator(**kwargs):
            yield sv

    @staticmethod
    def filter_regions(
        v: SummaryVariant, regions: list[Region],
    ) -> bool:
        """Return True if v is in regions."""
        pos = v.position
        assert pos is not None

        end_pos = v.end_position if v.end_position is not None else v.position

        for reg in regions:
            if reg.chrom != v.chromosome:
                continue
            if RawFamilyVariants._region_overlaps(reg, pos, end_pos):
                return True
        return False

    @staticmethod
    def _region_overlaps(reg: Region, pos: int, end_pos: int) -> bool:
        """Return True if the bounds of reg overlap [pos, end_pos].

        The bounds are inclusive. A region with only a stop compares pos,
        and a region with only a start compares end_pos.
        """
        start = reg.start
        stop = reg.stop
        if start is None:
            return stop is None or pos <= stop
        if stop is None:
            return end_pos >= start
        assert start <= stop
        return (
            start <= pos <= stop
            or start <= end_pos <= stop
            or (start >= pos and stop <= end_pos)
        )

    @staticmethod
    def filter_real_attr(
        allele: SummaryAllele,
        real_attr_filter: RealAttrFilterType, *,
        is_frequency: bool = False,
    ) -> bool:
        """Return True if allele's attrs are within bounds.

        The bounds are specified in real_attr_filter.
        Null values pass only frequency filters without a lower bound.
        A NaN value counts as null. The in-memory storage reads a NaN
        score back as None, so the schema2 storages, which keep the NaN,
        must give the same result.
        """
        result = []
        for key, ranges in real_attr_filter:
            if not allele.has_attribute(key):
                return False

            val = allele.get_attribute(key)
            rmin, rmax = ranges
            if _is_null(val):
                result.append(is_frequency and rmin is None)
            elif rmin is None:
                result.append(rmax is None or val <= rmax)
            elif rmax is None:
                result.append(val >= rmin)
            else:
                result.append(rmin <= val <= rmax)
        return all(result)

    @staticmethod
    def _matches_categorical_attributes(
        allele: SummaryAllele,
        constraints: CategoricalAttrFilterType,
        column_types: Mapping[str, str] | None,
    ) -> bool:
        """Return whether every categorical attribute meets its constraint."""
        for key, values in constraints:
            value = (
                getattr(allele, key) if key in _SUMMARY_COLUMN_PROPERTIES
                else None
            )
            if value is None:
                value = allele.get_attribute(key)
            if isinstance(value, Allele.Type):
                value = value.value
            column_type = column_types.get(key) if column_types else None
            if values is None:
                if value is not None:
                    return False
            elif value is None or (values and not any(
                _matches_categorical_value(value, selection, column_type)
                for selection in values
            )):
                return False
        return True

    @staticmethod
    def filter_gene_effects(
        v: SummaryAllele,
        effect_types: Sequence[str] | None,
        genes: Sequence[str] | None,
    ) -> bool:
        """Return True if variant's effects are in effect types and genes."""
        assert effect_types is not None or genes is not None
        if v.effects is None:
            return False

        gene_effects = v.effects.genes

        if effect_types is None:
            assert genes is not None
            result = [ge for ge in gene_effects if ge.symbol in genes]
        elif genes is None:
            result = [ge for ge in gene_effects if ge.effect in effect_types]
        else:
            result = [
                ge
                for ge in gene_effects
                if ge.effect in effect_types and ge.symbol in genes
            ]
        if result:
            v.matched_gene_effects = result
            return True
        return False

    @staticmethod
    def _match_inheritance(
        allele: FamilyAllele, inheritance: list[Matcher],
    ) -> bool:
        """Return True if each inheritance matcher accepts the allele."""
        for matcher in inheritance:
            allele_inheritance = 0
            for inh in allele.inheritance_in_members:
                allele_inheritance |= inh.value
            if not matcher(allele_inheritance):
                return False
        return True

    @classmethod
    def _filter_allele_attributes(
        cls,
        allele: FamilyAllele,
        inheritance: list[Matcher] | None,
        real_attr_filter: RealAttrFilterType | None,
        frequency_filter: RealAttrFilterType | None, *,
        ultra_rare: bool | None,
    ) -> bool:
        """Return True if the allele passes the inheritance and attr checks."""
        if inheritance is not None and \
                not cls._match_inheritance(allele, inheritance):
            return False
        if real_attr_filter is not None and \
                not cls.filter_real_attr(allele, real_attr_filter):
            return False
        if frequency_filter is not None and \
                not cls.filter_real_attr(
                    allele, frequency_filter, is_frequency=True):
            return False
        return not ultra_rare or cls.filter_real_attr(
            allele, [("af_allele_count", (None, 1))], is_frequency=True)

    @classmethod
    def _filter_allele_values(
        cls,
        allele: FamilyAllele,
        inheritance: list[Matcher] | None,
        real_attr_filter: RealAttrFilterType | None,
        frequency_filter: RealAttrFilterType | None, *,
        ultra_rare: bool | None,
        genes: list[str] | None,
        effect_types: list[str] | None,
    ) -> bool:
        """Return True if the allele passes the attr and the gene checks."""
        if not cls._filter_allele_attributes(
                allele, inheritance, real_attr_filter, frequency_filter,
                ultra_rare=ultra_rare):
            return False
        if genes is None and effect_types is None:
            allele.matched_gene_effects = []
            return True
        return cls.filter_gene_effects(allele, effect_types, genes)

    @staticmethod
    def _match_members(
        matcher: Matcher,
        values: Sequence[Role | Sex | Status | None],
        zygosity: int,
    ) -> bool:
        """Return True if the matcher accepts the members with the allele."""
        allele_values = 0
        for value in values:
            if value is None:
                continue
            allele_values |= value.value
        return bool(matcher(allele_values, zygosity))

    @classmethod
    def _filter_allele_members(
        cls,
        allele: FamilyAllele,
        person_ids: Sequence[str] | None,
        roles: Matcher | None,
        sexes: Matcher | None,
        affected_statuses: Matcher | None,
    ) -> bool:
        """Return True if the members with the allele pass the checks."""
        if person_ids is not None and \
                not set(allele.variant_in_members) & set(person_ids):
            return False
        if roles is not None and not cls._match_members(
                roles, allele.allele_in_roles, allele.zygosity_in_roles):
            return False
        if sexes is not None and not cls._match_members(
                sexes, allele.allele_in_sexes, allele.zygosity_in_sexes):
            return False
        return affected_statuses is None or cls._match_members(
            affected_statuses,
            allele.allele_in_statuses, allele.zygosity_in_status)

    @classmethod
    def filter_allele(
        cls,
        allele: FamilyAllele, *,
        genes: list[str] | None = None,
        effect_types: list[str] | None = None,
        person_ids: Sequence[str] | None = None,
        inheritance: list[Matcher] | None = None,
        roles: Matcher | None = None,
        sexes: Matcher | None = None,
        affected_statuses: Matcher | None = None,
        variant_type: Matcher | None = None,
        real_attr_filter: RealAttrFilterType | None = None,
        categorical_attr_filter: CategoricalAttrFilterType | None = None,
        categorical_column_types: Mapping[str, str] | None = None,
        ultra_rare: bool | None = None,
        frequency_filter: RealAttrFilterType | None = None,
        return_reference: bool | None = None,
        return_unknown: bool | None = None,
        **kwargs: Any,  # ruff: ignore[unused-class-method-argument]
    ) -> bool:
        # pylint: disable=too-many-arguments,unused-argument
        """Return True if a family allele meets the required conditions."""
        assert isinstance(allele, FamilyAllele)
        if categorical_attr_filter is not None and \
                not cls._matches_categorical_attributes(
                    allele.summary_allele, categorical_attr_filter,
                    categorical_column_types):
            return False
        # Each query calls this method once for each allele. When all the
        # filters of a helper are None, the checks below skip the call of
        # that helper, so the unfiltered path makes no extra call. A chained
        # `is` check is true only when each of its operands is None.
        if (
            real_attr_filter is frequency_filter is None is inheritance
            and ultra_rare is None
            and genes is effect_types is None
        ):
            allele.matched_gene_effects = []
        elif not cls._filter_allele_values(
                allele, inheritance, real_attr_filter, frequency_filter,
                ultra_rare=ultra_rare, genes=genes, effect_types=effect_types):
            return False
        # `allele_index == 0` is the body of `is_reference_allele`. It
        # skips one property call on the unfiltered path.
        if variant_type is not None:
            if not variant_type(allele.allele_type.value):
                return False
        elif (
            allele.allele_index == 0
            and not return_reference
            and not return_unknown
        ):
            return False

        if roles is sexes is affected_statuses is None is person_ids:
            return True
        return cls._filter_allele_members(
            allele, person_ids, roles, sexes, affected_statuses)

    @classmethod
    def filter_summary_allele(
        cls,
        allele: SummaryAllele, *,
        genes: list[str] | None = None,
        effect_types: list[str] | None = None,
        variant_type: Matcher | None = None,
        real_attr_filter: RealAttrFilterType | None = None,
        categorical_attr_filter: CategoricalAttrFilterType | None = None,
        categorical_column_types: Mapping[str, str] | None = None,
        ultra_rare: bool | None = None,
        frequency_filter: RealAttrFilterType | None = None,
        **kwargs: Any,  # ruff: ignore[unused-class-method-argument]
    ) -> bool:
        # pylint: disable=too-many-return-statements,too-many-branches
        # pylint: disable=unused-argument
        """Return True if a summary allele meets the required conditions."""
        assert isinstance(allele, SummaryAllele)
        if categorical_attr_filter is not None and \
                not cls._matches_categorical_attributes(
                    allele, categorical_attr_filter, categorical_column_types):
            return False
        if real_attr_filter is not None and \
                not cls.filter_real_attr(allele, real_attr_filter):
            return False
        if frequency_filter is not None and \
                not cls.filter_real_attr(
                    allele, frequency_filter, is_frequency=True):
            return False
        if ultra_rare and not cls.filter_real_attr(
                allele, [("af_allele_count", (None, 1))], is_frequency=True):
            return False

        if not (genes is effect_types is None) and \
                not cls.filter_gene_effects(allele, effect_types, genes):
            return False
        if variant_type is not None:
            return variant_type(allele.allele_type.value)

        return True

    @classmethod
    def filter_family_variant(
        cls, v: FamilyVariant, **kwargs: Any,
    ) -> bool:
        """Return true if variant meets conditions in kwargs."""
        if kwargs.get("regions") is not None and \
                not cls.filter_regions(v, kwargs["regions"]):
            return False
        family_ids = kwargs.get("family_ids")
        if family_ids is not None and v.family_id not in family_ids:
            return False
        if "filter" in kwargs:
            func = kwargs["filter"]
            if not func(v):
                return False
        return True

    @classmethod
    def filter_summary_variant(
        cls, v: SummaryVariant, **kwargs: Any,
    ) -> bool:
        """Return true if variant meets conditions in kwargs."""
        if kwargs.get("regions") is not None and \
                not cls.filter_regions(v, kwargs["regions"]):
            return False
        if "filter" in kwargs:
            func = kwargs["filter"]
            if not func(v):
                return False
        return True

    @classmethod
    def summary_variant_filter_function(
        cls, **kwargs: Any,
    ) -> Callable[[SummaryVariant], SummaryVariant | None]:
        """Return a filter function that checks the conditions in kwargs."""
        return_reference = kwargs.get("return_reference", False)
        seen = kwargs.get("seen", set())
        variant_type = kwargs.get("variant_type")
        allele_kwargs = (
            {**kwargs, "variant_type": None} if variant_type is None else kwargs
        )

        def filter_func(sv: SummaryVariant) -> SummaryVariant | None:
            nonlocal allele_kwargs
            if sv is None:
                return None
            if sv.svuid in seen:
                return None
            seen.add(sv.svuid)

            if not cls.filter_summary_variant(sv, **kwargs):
                return None

            if variant_type is not None and allele_kwargs is kwargs:
                variant_type_matcher = transform_attribute_query_to_function(
                    Allele.Type, variant_type,
                    Allele.TYPE_DISPLAY_NAME,
                )
                allele_kwargs = {**kwargs, "variant_type": variant_type_matcher}

            alleles = sv.alleles
            alleles_matched = []
            for allele in alleles:
                if cls.filter_summary_allele(allele, **allele_kwargs):
                    if allele.allele_index == 0 and not return_reference:
                        continue
                    alleles_matched.append(allele.allele_index)

            if not alleles_matched:
                return None
            sv.set_matched_alleles(alleles_matched)
            return sv

        return filter_func

    def build_summary_variants_query_runner(
        self, **kwargs: Any,
    ) -> RawVariantsQueryRunner:
        """Return a query runner for the summary variants."""
        filter_func = RawFamilyVariants\
            .summary_variant_filter_function(
                categorical_column_types=self._categorical_column_types,
                **kwargs,
            )
        return RawVariantsQueryRunner(
            variants_iterator=self.summary_variants_iterator(),
            deserializer=filter_func)

    @classmethod
    def family_variant_filter_function(
        cls, *,
        regions: list[Region] | None = None,
        genes: list[str] | None = None,
        effect_types: list[str] | None = None,
        family_ids: Sequence[str] | None = None,
        person_ids: Sequence[str] | None = None,
        inheritance: list[str] | str | None = None,
        roles: str | None = None,
        sexes: str | None = None,
        affected_statuses: str | None = None,
        variant_type: str | None = None,
        real_attr_filter: RealAttrFilterType | None = None,
        categorical_attr_filter: CategoricalAttrFilterType | None = None,
        categorical_column_types: Mapping[str, str] | None = None,
        ultra_rare: bool | None = None,
        frequency_filter: RealAttrFilterType | None = None,
        return_reference: bool | None = None,
        return_unknown: bool | None = None,
    ) -> Callable[[FamilyVariant], FamilyVariant | None]:
        """Return a function that filters variants."""
        # A return_reference or a return_unknown of None means False.
        return_reference = bool(return_reference)
        return_unknown = bool(return_unknown)
        seen = set()

        (
            inheritance_matchers, variant_type_matcher, roles_matcher,
            sexes_matcher, statuses_matcher,
        ) = cls._build_family_matchers(
            inheritance, variant_type, roles, sexes, affected_statuses)

        def filter_func(v: FamilyVariant) -> FamilyVariant | None:
            try:
                if v is None or v.fvuid in seen:
                    return None
                seen.add(v.fvuid)

                if v.is_unknown() and not return_unknown:
                    logger.error(
                        "unknown variants selected but not requested %s", v)
                    return None

                if not cls.filter_family_variant(
                    v, regions=regions, family_ids=family_ids,

                ):
                    logger.info(
                        "family variants selected but not requested %s", v)
                    return None

                alleles_matched = cls._match_family_alleles(
                    v,
                    genes=genes,
                    effect_types=effect_types,
                    person_ids=person_ids,
                    inheritance=inheritance_matchers,
                    roles=roles_matcher,
                    sexes=sexes_matcher,
                    affected_statuses=statuses_matcher,
                    variant_type=variant_type_matcher,
                    real_attr_filter=real_attr_filter,
                    categorical_attr_filter=categorical_attr_filter,
                    categorical_column_types=categorical_column_types,
                    ultra_rare=ultra_rare,
                    frequency_filter=frequency_filter,
                    return_reference=return_reference,
                    return_unknown=return_unknown,
                )
                if alleles_matched:
                    v.set_matched_alleles(alleles_matched)
                    return v
                logger.info("no matched alleles for family variant: %s", v)
            except Exception as ex:
                logger.warning(
                    "unexpected error: %s; %s", ex, v, exc_info=True)
                return None
            return None

        return filter_func

    @staticmethod
    def _build_family_matchers(
        inheritance: list[str] | str | None,
        variant_type: str | None,
        roles: str | None,
        sexes: str | None,
        affected_statuses: str | None,
    ) -> tuple[
        list[Matcher] | None, Matcher | None, Matcher | None,
        Matcher | None, Matcher | None,
    ]:
        """Return the matchers of the queries of a family variants filter.

        The tuple holds the inheritance matchers and the matchers of the
        variant type, the roles, the sexes and the affected statuses. Each
        query of None gives a matcher of None.
        """
        inheritance_matchers = None
        if inheritance is not None:
            if not isinstance(inheritance, list):
                inheritance = [inheritance]
            inheritance_matchers = [
                transform_attribute_query_to_function(Inheritance, query)
                for query in inheritance
            ]

        variant_type_matcher = None
        if variant_type is not None:
            variant_type_matcher = transform_attribute_query_to_function(
                Allele.Type, variant_type, Allele.TYPE_DISPLAY_NAME,
            )

        roles_matcher = None
        if roles is not None:
            roles_matcher = transform_attribute_query_to_function(
                Role, roles, complementary_type=Zygosity,
            )

        sexes_matcher = None
        if sexes is not None:
            sexes_matcher = transform_attribute_query_to_function(
                Sex, sexes, aliases=Sex.aliases(), complementary_type=Zygosity)
        statuses_matcher = None
        if affected_statuses is not None:
            statuses_matcher = transform_attribute_query_to_function(
                Status, affected_statuses, complementary_type=Zygosity)
        return (
            inheritance_matchers, variant_type_matcher, roles_matcher,
            sexes_matcher, statuses_matcher,
        )

    @classmethod
    def _match_family_alleles(
        cls,
        v: FamilyVariant, *,
        genes: list[str] | None,
        effect_types: list[str] | None,
        person_ids: Sequence[str] | None,
        inheritance: list[Matcher] | None,
        roles: Matcher | None,
        sexes: Matcher | None,
        affected_statuses: Matcher | None,
        variant_type: Matcher | None,
        real_attr_filter: RealAttrFilterType | None,
        categorical_attr_filter: CategoricalAttrFilterType | None,
        categorical_column_types: Mapping[str, str] | None,
        ultra_rare: bool | None,
        frequency_filter: RealAttrFilterType | None,
        return_reference: bool,
        return_unknown: bool,
    ) -> list[int]:
        """Return the indexes of the alleles of v that pass filter_allele.

        The reference allele is skipped when return_reference is false.
        """
        # pylint: disable=too-many-arguments
        alleles_matched = []
        for allele in v.alleles:
            if allele.allele_index == 0 and not return_reference:
                continue
            fa = cast(FamilyAllele, allele)
            if cls.filter_allele(
                fa,
                genes=genes,
                effect_types=effect_types,
                person_ids=person_ids,
                inheritance=inheritance,
                roles=roles,
                sexes=sexes,
                affected_statuses=affected_statuses,
                variant_type=variant_type,
                real_attr_filter=real_attr_filter,
                categorical_attr_filter=categorical_attr_filter,
                categorical_column_types=categorical_column_types,
                ultra_rare=ultra_rare,
                frequency_filter=frequency_filter,
                return_reference=return_reference,
                return_unknown=return_unknown,
            ):
                alleles_matched.append(allele.allele_index)
        return alleles_matched

    def build_family_variants_query_runner(
        self, *,
        regions: list[Region] | None = None,
        genes: list[str] | None = None,
        effect_types: list[str] | None = None,
        family_ids: Sequence[str] | None = None,
        person_ids: Sequence[str] | None = None,
        inheritance: list[str] | None = None,
        roles_in_parent: str | None = None,
        roles_in_child: str | None = None,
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
        tags_query: TagsQuery | None = None,
        **kwargs: Any,  # ruff: ignore[unused-method-argument]
    ) -> RawVariantsQueryRunner:
        # pylint: disable=too-many-arguments,unused-argument
        """Return a query runner for the family variants."""
        # In memory variants does not inherit QueryVariantsBase,
        # but is suitable for the tags to family IDs utility.
        roles = QueryVariantsBase.transform_roles_to_single_role_string(
                roles_in_parent, roles_in_child, roles,
        )
        tag_family_ids = QueryVariantsBase.tags_to_family_ids(
            self, tags_query,  # type: ignore
        )
        if tag_family_ids is not None:
            if family_ids is not None:
                family_ids = list(set(family_ids).intersection(tag_family_ids))
            else:
                family_ids = list(tag_family_ids)
        filter_func = RawFamilyVariants.family_variant_filter_function(
            regions=regions,
            genes=genes,
            effect_types=effect_types,
            family_ids=family_ids,
            person_ids=person_ids,
            inheritance=inheritance,
            roles=roles,
            sexes=sexes,
            affected_statuses=affected_statuses,
            variant_type=variant_type,
            real_attr_filter=real_attr_filter,
            categorical_attr_filter=categorical_attr_filter,
            categorical_column_types=self._categorical_column_types,
            ultra_rare=ultra_rare,
            frequency_filter=frequency_filter,
            return_reference=return_reference,
            return_unknown=return_unknown)

        return RawVariantsQueryRunner(
            variants_iterator=self.family_variants_iterator(),
            deserializer=filter_func)


class RawMemoryVariants(RawFamilyVariants):
    """Store variants in memory."""

    def __init__(
        self, full_variants: list[tuple[SummaryVariant, list[FamilyVariant]]],
        families: FamiliesData,
        categorical_column_types: Mapping[str, str] | None = None,
    ) -> None:
        super().__init__(families, categorical_column_types)
        self._full_variants = full_variants
        for summary_variant, family_variants in full_variants:
            self._populate_summary_attributes(summary_variant, family_variants)

    @staticmethod
    def _populate_summary_attributes(
        sv: SummaryVariant, fvs: list[FamilyVariant],
    ) -> None:
        seen_in_status = sv.allele_count * [0]
        seen_as_denovo = sv.allele_count * [False]
        family_variants_count = sv.allele_count * [0]

        for fv in fvs:
            for aa in fv.alt_alleles:
                fa = cast(FamilyAllele, aa)
                seen_in_status[fa.allele_index] = reduce(
                    lambda t, s: t | s.value,
                    filter(None, fa.allele_in_statuses),
                    seen_in_status[fa.allele_index])
                seen_as_denovo[fa.allele_index] = reduce(
                    lambda t, s: t or (s == Inheritance.denovo),
                    filter(None, fa.inheritance_in_members),
                    seen_as_denovo[fa.allele_index])
                family_variants_count[fa.allele_index] += 1
        sv.update_attributes({
            "seen_in_status": seen_in_status[1:],
            "seen_as_denovo": seen_as_denovo[1:],
            "family_variants_count": family_variants_count[1:],
            "family_alleles_count": family_variants_count[1:],
        })

    def has_affected_status_queries(self) -> bool:
        return False

    @property
    def full_variants(
        self,
    ) -> list[tuple[SummaryVariant, list[FamilyVariant]]]:
        """Return the full list of variants."""
        return self._full_variants

    def full_variants_iterator(
        self, **_kwargs: Any,
    ) -> Iterator[tuple[SummaryVariant, list[FamilyVariant]]]:
        yield from self.full_variants
