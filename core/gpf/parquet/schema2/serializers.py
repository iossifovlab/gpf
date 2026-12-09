from __future__ import annotations

import abc
import functools
import json
import logging
import operator
from itertools import starmap
from typing import Any, cast

import pyarrow as pa
from gain.annotation.annotation_config import Attribute

from gpf.variants.attributes import (
    Inheritance,
    Role,
    Sex,
    Status,
    TransmissionType,
)
from gpf.variants.core import Allele
from gpf.variants.family_variant import FamilyAllele, FamilyVariant
from gpf.variants.variant import SummaryAllele, SummaryVariant

logger = logging.getLogger(__name__)

SUMMARY_ALLELE_BASE_SCHEMA: dict[str, Any] = {
    "bucket_index": pa.int32(),
    "summary_index": pa.int32(),
    "allele_index": pa.int32(),
    "sj_index": pa.int64(),
    "chromosome": pa.string(),
    "position": pa.int32(),
    "end_position": pa.int32(),
    "effect_gene": pa.list_(
        pa.struct([
            pa.field("effect_gene_symbols", pa.string()),
            pa.field("effect_types", pa.string()),
        ]),
    ),
    "variant_type": pa.int8(),
    "transmission_type": pa.int8(),
    "reference": pa.string(),
    "af_allele_count": pa.int32(),
    "af_allele_freq": pa.float32(),
    "af_parents_called_count": pa.int32(),
    "af_parents_called_percent": pa.float32(),
    "seen_as_denovo": pa.bool_(),
    "seen_in_status": pa.int8(),
    "family_variants_count": pa.int32(),
    "family_alleles_count": pa.int32(),
}

FAMILY_ALLELE_BASE_SCHEMA: dict[str, Any] = {
    "bucket_index": pa.int32(),
    "summary_index": pa.int32(),
    "allele_index": pa.int32(),
    "sj_index": pa.int64(),
    "family_index": pa.int32(),
    "family_id": pa.string(),
    "member_ids": pa.list_(pa.string()),
    "is_denovo": pa.int8(),
    "allele_in_sexes": pa.int8(),
    "allele_in_statuses": pa.int8(),
    "allele_in_roles": pa.int32(),
    "inheritance_in_members": pa.int16(),
    "zygosity_in_status": pa.int8(),
    "zygosity_in_roles": pa.int64(),
    "zygosity_in_sexes": pa.int16(),
    "allele_in_members": pa.list_(pa.string()),
}

ENUM_PROPERTIES: dict[str, Any] = {
    "variant_type": Allele.Type,
    "transmission_type": TransmissionType,
    "allele_in_sexes": Sex,
    "allele_in_roles": Role,
    "allele_in_statuses": Status,
    "inheritance_in_members": Inheritance,
}


def build_summary_schema(
    annotation_schema: list[Attribute],
) -> pa.Schema:
    """Build the schema for the summary alleles."""
    fields = list(
        starmap(pa.field, SUMMARY_ALLELE_BASE_SCHEMA.items()))
    fields.append(pa.field("summary_variant_data", pa.binary()))

    annotation_type_to_pa_type = {
        "float": pa.float32(),
        "int": pa.int32(),
        "str": pa.string(),
    }

    if annotation_schema is not None:
        for attr in annotation_schema:
            if attr.internal:
                continue
            # Use the raw declared (spec) value type, NOT the
            # post-aggregation type. A str score's default `list`
            # aggregator reports get_value_type()=="list", which isn't a
            # scalar parquet type and would drop the column (e.g. CLNSIG)
            # so score filters later fail with a duckdb Binder error. The
            # aggregated value is stringified into this column (see
            # processing_pipeline.py). Do NOT change to aggregated=True.
            value_type = attr.get_value_type(aggregated=False)
            if value_type in annotation_type_to_pa_type:
                fields.append(
                    pa.field(
                        attr.name,
                        annotation_type_to_pa_type[value_type],
                    ),
                )
    return pa.schema(fields)


def build_family_schema() -> pa.Schema:
    """Build the schema for the family alleles."""
    fields = list(starmap(pa.field, FAMILY_ALLELE_BASE_SCHEMA.items()))
    fields.append(pa.field("family_variant_data", pa.binary()))
    return pa.schema(fields)


class AlleleParquetSerializer(abc.ABC):
    """Base class for serializing alleles to parquet format."""

    def __init__(
        self, annotation_schema: list[Attribute],
        extra_attributes: list[str] | None = None,
    ) -> None:
        self.annotation_schema = annotation_schema
        self._schema: pa.Schema | None = None

        self.extra_attributes = []
        if extra_attributes:
            self.extra_attributes = extra_attributes[:]

    def _get_searchable_prop_value(
        self, allele: SummaryAllele | FamilyAllele,
        spr: str,
    ) -> Any:
        prop_value = getattr(allele, spr, None)

        if prop_value is None:
            prop_value = allele.get_attribute(spr)
        if prop_value and spr in ENUM_PROPERTIES:
            if isinstance(prop_value, list):
                prop_value = functools.reduce(
                    operator.or_,
                    [enum.value for enum in prop_value if enum is not None],
                    0,
                )
            else:
                prop_value = prop_value.value
        return prop_value

    @abc.abstractmethod
    def schema(self) -> pa.Schema:
        """Lazy construct and return the schema for the summary alleles."""

    @abc.abstractmethod
    def blob_column(self) -> str:
        """Return the name of the column that contains the variant blob."""

    @abc.abstractmethod
    def build_allele_record_dict(
        self, allele: SummaryAllele | FamilyAllele,
        variant_blob: bytes,
    ) -> dict[str, Any]:
        """Build a record from allele data in the form of a dict."""


class SummaryAlleleParquetSerializer(AlleleParquetSerializer):
    """Serialize summary alleles for parquet storage."""

    def schema(self) -> pa.Schema:
        """Lazy construct and return the schema for the summary alleles."""
        if self._schema is None:
            self._schema = self.build_schema(
                self.annotation_schema,
            )
        return self._schema

    def blob_column(self) -> str:
        return "summary_variant_data"

    @classmethod
    def build_schema(
        cls, annotation_schema: list[Attribute],
    ) -> pa.Schema:
        """Build the schema for the summary alleles."""
        return build_summary_schema(annotation_schema)

    @classmethod
    def build_blob_schema(
        cls, annotation_schema: list[Attribute],
    ) -> dict[str, str]:

        schema_summary = cls.build_schema(annotation_schema)
        return {
            f.name: str(f.type)
            for f in schema_summary
            if f.name not in {
                "effect_gene", "summary_variant_data", "chromosome",
            }
        }

    def build_allele_record_dict(
        self, allele: SummaryAllele,
        variant_blob: bytes,
    ) -> dict[str, Any]:
        """Build a record of summary allele data in the form of a dict."""
        allele_data = {"summary_variant_data": variant_blob}

        for spr in SUMMARY_ALLELE_BASE_SCHEMA:

            if spr == "effect_gene":
                if allele.effect_types is None:
                    assert allele.effect_gene_symbols is None
                    prop_value = [
                        {"effect_types": None, "effect_gene_symbols": None},
                    ]
                else:
                    prop_value = [
                        {"effect_types": e[0], "effect_gene_symbols": e[1]}
                        for e in zip(
                            allele.effect_types,
                            allele.effect_gene_symbols,
                            strict=True,
                        )
                    ]
            else:
                prop_value = self._get_searchable_prop_value(allele, spr)

            allele_data[spr] = prop_value  # type: ignore

        if self.annotation_schema is not None:
            for attr in self.annotation_schema:
                if attr.internal:
                    continue
                allele_data[attr.name] = allele.get_attribute(attr.name)

        return allele_data


class FamilyAlleleParquetSerializer(AlleleParquetSerializer):
    """Serialize family alleles."""

    def schema(self) -> pa.Schema:
        """Lazy construct and return the schema for the family alleles."""
        if self._schema is None:
            self._schema = self.build_schema()
        return self._schema

    def blob_column(self) -> str:
        return "family_variant_data"

    @classmethod
    def build_schema(cls) -> pa.Schema:
        """Build the schema for the family alleles."""
        return build_family_schema()

    def build_allele_record_dict(
        self, allele: SummaryAllele | FamilyAllele,
        variant_blob: bytes,
    ) -> dict[str, Any]:
        """Build a batch of family allele data in the form of a dict."""
        allele_data: dict[str, Any] = {
            "family_variant_data": variant_blob,
        }

        for spr in FAMILY_ALLELE_BASE_SCHEMA:
            prop_value = self._get_searchable_prop_value(allele, spr)

            allele_data[spr] = prop_value

        allele_in_member = allele_data["allele_in_members"]
        allele_data["allele_in_members"] = [
            m for m in allele_in_member if m is not None
        ]

        return allele_data


class VariantsDataSerializer(abc.ABC):
    """Interface for serializing family and summary alleles."""

    @abc.abstractmethod
    def serialize_family(
        self, variant: FamilyVariant,
    ) -> bytes:
        """Serialize a family variant part to a byte string."""

    @abc.abstractmethod
    def serialize_summary(
        self, variant: SummaryVariant,
    ) -> bytes:
        """Serialize a summary variant to a byte string."""

    @abc.abstractmethod
    def deserialize_family_record(
        self, data: bytes,
    ) -> dict[str, Any]:
        """Deserialize a family allele from a byte string."""

    @abc.abstractmethod
    def deserialize_summary_record(
        self, data: bytes,
    ) -> list[dict[str, Any]]:
        """Deserialize a summary allele from a byte string."""

    @staticmethod
    def build_serializer(
        *, include_reference: bool = False,
    ) -> VariantsDataSerializer:
        """Build a serializer based on the metadata."""
        return JsonVariantsDataSerializer(include_reference=include_reference)


class JsonVariantsDataSerializer(VariantsDataSerializer):
    """Serialize family and summary alleles to json."""

    def __init__(self, *, include_reference: bool = False) -> None:
        self._include_reference = include_reference

    def serialize_family(
        self, variant: FamilyVariant,
    ) -> bytes:
        return json.dumps(variant.to_record(), sort_keys=True).encode()

    def serialize_summary(
        self, variant: SummaryVariant,
    ) -> bytes:
        return _encode_json_summary(
            variant, include_reference=self._include_reference)

    def deserialize_family_record(
        self, data: bytes,
    ) -> dict[str, Any]:
        return cast(dict[str, Any], json.loads(data))

    def deserialize_summary_record(
        self, data: bytes,
    ) -> list[dict[str, Any]]:
        return cast(list[dict[str, Any]], json.loads(data))


def _encode_json_summary(
    variant: SummaryVariant, *, include_reference: bool,
) -> bytes:
    record = (
        variant.to_record(include_reference=True)
        if include_reference else variant.to_record()
    )
    return json.dumps(record, sort_keys=True).encode()


def _serialize_summary_for_writer(
    serializer: VariantsDataSerializer,
    variant: SummaryVariant,
    *,
    include_reference: bool,
) -> bytes:
    serialize = serializer.serialize_summary
    # Custom methods keep their one-argument contract and control their blob.
    # A wrapper can opt in through the JSON serializer's constructor.
    if include_reference and (
        getattr(serialize, "__func__", None)
        is JsonVariantsDataSerializer.serialize_summary
    ):
        return _encode_json_summary(variant, include_reference=True)
    return serialize(variant)
