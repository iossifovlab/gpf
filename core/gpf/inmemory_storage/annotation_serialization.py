"""Base classes and helpers for variant loaders."""
from __future__ import annotations

import logging
import os
import pathlib
import time
from collections.abc import Mapping

import numpy as np
import pandas as pd
from gain.annotation.annotation_pipeline import AnnotationPipeline
from gain.effect_annotation.effect import AlleleEffects

from gpf.variants.family_variant import FamilyVariant
from gpf.variants.variant import SummaryVariant
from gpf.variants_loaders.raw.loader import (
    VariantsLoader,
)

logger = logging.getLogger(__name__)

SEP1 = "!"
SEP2 = "|"
SEP3 = ":"

CLEAN_UP_COLUMNS: set[str] = {
    "alternatives_data",
    "family_variant_index",
    "family_id",
    "variant_sexes",
    "variant_roles",
    "variant_inheritance",
    "variant_in_member",
    "genotype_data",
    "best_state_data",
    "genetic_model_data",
    "inheritance_data",
    "frequency_data",
    "genomic_scores_data",
    "effect_type",
    "effect_gene",
}


def build_annotation_filename(filename: str) -> str:
    """Return the corresponding annotation file for filename."""
    path = pathlib.Path(filename)
    suffixes = path.suffixes

    if not suffixes:
        return f"{filename}-eff.txt"

    suffix = "".join(suffixes)
    replace_with = suffix.replace(".", "-")
    filename = filename.replace(suffix, replace_with)

    return f"{filename}-eff.txt"


def variants_loader_annotate_and_save(
    variants_loader: VariantsLoader,
    annotation_pipeline: AnnotationPipeline,
    annotation_filename: str,
    sep: str = "\t",
) -> None:
    """Annotate variants and save annotation to a file."""
    common_columns = [
        "chrom",
        "position",
        "reference",
        "alternative",
        "bucket_index",
        "summary_index",
        "allele_index",
        "allele_count",
    ]

    annotation_schema = annotation_pipeline.get_attributes()
    other_columns = list(
        filter(
            lambda name: name not in common_columns
            and name not in CLEAN_UP_COLUMNS,
            [attr.name for attr in annotation_schema],
        ),
    )

    header = common_columns.copy()
    header.extend(["effects"])
    header.extend(other_columns)

    with open(annotation_filename, "w", encoding="utf8") as outfile, \
            annotation_pipeline.open() as pipeline:

        outfile.write(sep.join(header))
        outfile.write("\n")

        internal_attributes = {
            attr.name for attr in pipeline.get_attributes()
            if attr.internal
        }

        for (sv, _fv) in variants_loader.full_variants_iterator():
            for sa in sv.alt_alleles:
                attributes = annotation_pipeline.annotate(sa.get_annotatable())
                if "allele_effects" in attributes:
                    allele_effects = attributes["allele_effects"]
                    assert isinstance(allele_effects, AlleleEffects), \
                        attributes
                    # pylint: disable=protected-access
                    sa._effects = allele_effects  # ruff: ignore[private-member-access]
                    del attributes["allele_effects"]
                public_attributes = {
                    key: value for key, value in attributes.items()
                    if key not in internal_attributes
                }
                sa.update_attributes(public_attributes)
            for allele_index, sa in enumerate(sv.alleles):

                line = []
                rec = sa.attributes
                rec["allele_index"] = allele_index

                line_values = [
                    *[rec.get(col, "") for col in common_columns],
                    sa.effects,
                    *[rec.get(col, "") for col in other_columns],
                ]

                line = [
                    str(value) if value is not None else ""
                    for value in line_values
                ]

                outfile.write(sep.join(line))
                outfile.write("\n")


def _convert_array_of_strings(token: str) -> list[str] | None:
    if not token:
        return None
    token = token.strip()
    return [w.strip() for w in token.split(SEP1)]


def _convert_string(token: str) -> str | None:
    if not token:
        return None
    return token


def _load_annotation_file(
    annotation_filename: str,
    sep: str = "\t",
    annotation_types: Mapping[str, str] | None = None,
) -> pd.DataFrame:
    assert os.path.exists(annotation_filename)
    annot_df = pd.read_csv(
        annotation_filename,
        sep=sep,
        index_col=False,
        dtype={
            "chrom": str,
            "position": np.int32,
        },
        converters={
            **{
                key: _convert_string
                for key, value_type in (annotation_types or {}).items()
                if value_type == "str"
            },
            "cshl_variant": _convert_string,
            "effects": _convert_string,
            "effect_gene_genes": _convert_array_of_strings,
            "effect_gene_types": _convert_array_of_strings,
            "effect_details_transcript_ids": _convert_array_of_strings,
            "effect_details_details": _convert_array_of_strings,
        },
        encoding="utf-8",
    ).replace({np.nan: None})
    special_columns = set(annot_df.columns) & {
        "alternative", "effect_type",
    }

    for col in special_columns:
        annot_df[col] = (
            annot_df[col]
            .astype(object)
            .where(pd.notna(annot_df[col]), None)  # type: ignore[call-overload]
        )
    return annot_df


def variants_loader_load_annotation(
    variants_loader: VariantsLoader,
    annotation_filename: str,
    sep: str = "\t",
    annotation_types: Mapping[str, str] | None = None,
) -> list[tuple[SummaryVariant, list[FamilyVariant]]]:
    """Load variants and stored annotation file."""
    if not os.path.exists(annotation_filename):
        logger.warning("stored annotation missing %s", annotation_filename)
        return list(variants_loader.full_variants_iterator())

    result = []
    variant_iterator = variants_loader.full_variants_iterator()
    start = time.time()
    annot_df = _load_annotation_file(
        annotation_filename, sep=sep, annotation_types=annotation_types,
    )

    elapsed = time.time() - start
    logger.info(
        "Storred annotation file (%s) loaded in in %.2f sec",
        annotation_filename, elapsed)

    start = time.time()
    records = annot_df.to_dict(orient="records")
    index = 0

    while index < len(records):
        sumary_variant, family_variants = next(
            variant_iterator, (None, None))
        if sumary_variant is None:
            break
        assert family_variants is not None

        variant_records = []

        current_record = records[index]
        assert "summary_index" in current_record, \
            list(current_record.keys())

        while current_record["summary_index"] == \
                sumary_variant.summary_index:
            variant_records.append(current_record)
            index += 1
            if index >= len(records):
                break
            current_record = records[index]

        assert len(variant_records) > 0, sumary_variant

        for sallele in sumary_variant.alleles:
            sallele.update_attributes(
                variant_records[sallele.allele_index])  # type: ignore
        result.append((sumary_variant, family_variants))

    elapsed = time.time() - start
    logger.info(
        "Storred annotation file (%s) parsed in %.2f sec",
        annotation_filename, elapsed)
    return result
