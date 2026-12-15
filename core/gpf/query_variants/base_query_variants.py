import abc
import logging
from typing import Any

import numpy as np
from gain.utils.regions import Region

from gpf.parquet.schema2.serializers import VariantsDataSerializer
from gpf.pedigrees.families_data import FamiliesData
from gpf.pedigrees.family import FamilyTag
from gpf.pedigrees.family_tag_builder import check_family_tags_query
from gpf.query_variants.query_runners import QueryRunner
from gpf.query_variants.sql.schema2.sql_query_builder import (
    TagsQuery,
    ZygosityQuery,
)
from gpf.variants.attributes import Inheritance
from gpf.variants.family_variant import FamilyVariant
from gpf.variants.variant import SummaryVariant, SummaryVariantFactory

RealAttrFilterType = list[tuple[str, tuple[float | None, float | None]]]

logger = logging.getLogger(__name__)


class QueryVariants(abc.ABC):
    """Abstract class for querying variants interface."""

    def __init__(self, families: FamiliesData) -> None:
        self._families: FamiliesData = families

    @property
    def families(self) -> FamiliesData:
        """Return families data."""
        return self._families

    @abc.abstractmethod
    def has_affected_status_queries(self) -> bool:
        """Return True if the storage supports affected status queries."""

    @staticmethod
    def transform_roles_to_single_role_string(
        roles_in_parent: str | None, roles_in_child: str | None,
        roles: str | None = None,
    ) -> str | None:
        """
        Transform roles arguments into singular roles argument.

        Helper method for supporting legacy backends.

        Raises ValueError if combined and split roles are both supplied.
        To require both predicates, pass one expression in `roles`, such as
        `roles="(sib) and (prb)"`. To keep only the child filter in that
        example, pass `roles_in_child="prb"` alone.
        """
        if roles_in_child is None and roles_in_parent is None:
            return roles
        if roles is not None:
            raise ValueError(
                "roles cannot be combined with roles_in_parent or "
                "roles_in_child. Use a single explicit expression in roles "
                "to require multiple predicates, or pass only the split "
                "arguments to keep their filters.")
        if roles_in_parent and roles_in_child:
            return f"({roles_in_parent}) and ({roles_in_child})"
        return roles_in_child or roles_in_parent

    def tags_to_family_ids(
        self, tags_query: TagsQuery | None = None,
    ) -> set[str] | None:
        """Transform a query for tags into a set of family IDs."""
        if tags_query is None:
            return None

        if tags_query.selected_family_tags is None \
                and tags_query.deselected_family_tags is None:
            return None

        if isinstance(tags_query.selected_family_tags, list):
            include_tags = {
                FamilyTag.from_label(label)
                for label
                in tags_query.selected_family_tags
            }
        else:
            include_tags = set[FamilyTag]()
        if isinstance(tags_query.deselected_family_tags, list):
            exclude_tags = {
                FamilyTag.from_label(label)
                for label
                in tags_query.deselected_family_tags
            }
        else:
            exclude_tags = set[FamilyTag]()

        family_ids: set[str] = set()
        for family_id, family in self.families.items():
            if check_family_tags_query(
                family,
                or_mode=tags_query.tags_or_mode,
                include_tags=include_tags,
                exclude_tags=exclude_tags,
            ):
                family_ids.add(family_id)

        return family_ids

    @abc.abstractmethod
    def build_summary_variants_query_runner(
        self, *,
        regions: list[Region] | None = None,
        genes: list[str] | None = None,
        effect_types: list[str] | None = None,
        variant_type: str | None = None,
        real_attr_filter: RealAttrFilterType | None = None,
        ultra_rare: bool | None = None,
        frequency_filter: RealAttrFilterType | None = None,
        return_reference: bool | None = None,
        return_unknown: bool | None = None,
        limit: int | None = None,
        **kwargs: Any,
    ) -> QueryRunner | None:
        """Create query runner for searching summary variants."""

    @abc.abstractmethod
    def build_family_variants_query_runner(
        self, *,
        regions: list[Region] | None = None,
        genes: list[str] | None = None,
        effect_types: list[str] | None = None,
        family_ids: list[str] | None = None,
        person_ids: list[str] | None = None,
        inheritance: list[str] | None = None,
        roles_in_parent: str | None = None,
        roles_in_child: str | None = None,
        roles: str | None = None,
        sexes: str | None = None,
        affected_statuses: str | None = None,
        variant_type: str | None = None,
        real_attr_filter: RealAttrFilterType | None = None,
        ultra_rare: bool | None = None,
        frequency_filter: RealAttrFilterType | None = None,
        return_reference: bool | None = None,
        return_unknown: bool | None = None,
        limit: int | None = None,
        study_filters: list[str] | None = None,
        tags_query: TagsQuery | None = None,
        zygosity_query: ZygosityQuery | None = None,
        **kwargs: Any,
    ) -> QueryRunner | None:
        # pylint: disable=too-many-arguments
        """Create a query runner for searching family variants."""


class QueryVariantsBase(QueryVariants):
    """Base class variants for Schema2 query interface."""

    RUNNER_CLASS: type[QueryRunner]

    def __init__(
        self, families: FamiliesData,
    ) -> None:
        super().__init__(families)

        self.serializer: VariantsDataSerializer = \
            VariantsDataSerializer.build_serializer()
        # family_ids encountered in variant rows but absent from the
        # pedigree-derived families (e.g. families withdrawn from the
        # pedigree). Tracked so we warn at most once per family.
        self._missing_family_warned: set[str] = set()

    def has_affected_status_queries(self) -> bool:
        """Schema2 do support affected status queries."""
        return True

    def deserialize_summary_variant(
        self, sv_data: bytes,
    ) -> SummaryVariant:
        """Deserialize a summary variant from a summary blob."""
        sv_record = self.serializer.deserialize_summary_record(sv_data)
        return SummaryVariantFactory.summary_variant_from_records(
            sv_record,
        )

    def deserialize_family_variant(
        self, sv_data: bytes, fv_data: bytes,
    ) -> FamilyVariant | None:
        """Deserialize a family variant from a summary and family blobs.

        Returns ``None`` when the variant's family is not present in the
        pedigree-derived families. This makes a family that has been
        withdrawn from the study pedigree simply inaccessible at query
        time, rather than raising. The family-variant Parquet rows for
        such families are left in place but never surface.
        """
        fv_record = self.serializer.deserialize_family_record(fv_data)
        family_id = fv_record["family_id"]
        family = self.families.get(family_id)
        if family is None:
            if family_id not in self._missing_family_warned:
                self._missing_family_warned.add(family_id)
                logger.warning(
                    "family %r referenced by a family-variant row is not "
                    "present in the pedigree; skipping its variants",
                    family_id,
                )
            return None

        sv_record = self.serializer.deserialize_summary_record(sv_data)
        inheritance_in_members = {
            int(k): [Inheritance.from_value(inh) for inh in v]
            for k, v in fv_record["inheritance_in_members"].items()
        }
        fattributes = fv_record.get("family_variant_attributes")
        fv = FamilyVariant(
            SummaryVariantFactory.summary_variant_from_records(
                sv_record,
            ),
            family,
            family_id=family_id,
            member_ids=fv_record.get("member_ids"),
            genotype=np.array(fv_record["genotype"]),
            best_state=np.array(fv_record["best_state"]),
            inheritance_in_members=inheritance_in_members,
        )
        if fattributes:
            for fa, fattr in zip(
                    fv.family_alt_alleles, fattributes, strict=True):
                fa.update_attributes(fattr)
        ref_attributes = fv_record.get("family_reference_attributes")
        if ref_attributes:
            fv.ref_allele.update_attributes(ref_attributes)
        return fv
