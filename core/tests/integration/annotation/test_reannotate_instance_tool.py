# pylint: disable=W0621,C0114,C0116,W0212,W0613
import pathlib
import tempfile
import textwrap

import pytest
import pytest_mock

from gpf.gpf_instance import GPFInstance
from gpf.studies.study import GenotypeData
from gpf.tools.reannotate_instance import ReannotateInstanceTool, cli
from tests.integration.annotation.conftest import t4c8_study


def _reannotate_instance_with_score_two(
    instance: GPFInstance, work_dir: pathlib.Path,
) -> None:
    """Set a default annotation with resource "two" and reannotate."""
    instance_path = pathlib.Path(instance.dae_dir)
    (instance_path / "annotation.yaml").write_text(
        textwrap.dedent(
            """- position_score:
                    resource_id: two
            """),
    )

    with open(instance_path / "gpf_instance.yaml", "a") as f:
        f.write(
            textwrap.dedent(
                """
                annotation:
                    conf_file: annotation.yaml
                """,
            ),
        )

    cli([
        "-j", "1",  # Single job to avoid using multiprocessing
        "--work-dir", str(work_dir),
        "-i", str(instance_path / "gpf_instance.yaml"),
    ])
    instance.reload()


def test_reannotate_instance_tool(
    t4c8_instance: GPFInstance,
    tmp_path: pathlib.Path,
) -> None:
    """
    Basic reannotate instance tool case.
    """
    # Setup study
    t4c8_study(t4c8_instance)

    # Expect default annotation in study variants
    study = t4c8_instance.get_genotype_data("study")
    vs = list(study.query_variants())
    assert all(v.has_attribute("score_one") for v in vs)
    assert not any(v.has_attribute("score_two") for v in vs)

    _reannotate_instance_with_score_two(t4c8_instance, tmp_path)

    # Annotations should be updated
    study = t4c8_instance.get_genotype_data("study")
    vs = list(study.query_variants())

    assert all(v.has_attribute("score_two") for v in vs)
    assert not any(v.has_attribute("score_one") for v in vs)


def _reference_alleles(study: GenotypeData) -> set[tuple[str, str]]:
    """Return the family variants that match by a reference allele.

    Only the reference alleles of the study have a frequency of 60% or
    more, so each match of the query comes from an allele-0 row.
    """
    return {
        (fv.location, fv.family_id)
        for fv in study.query_variants(
            return_reference=True,
            frequency_filter=[("af_allele_freq", (60.0, None))],
        )
    }


def test_reannotate_instance_tool_keeps_reference_alleles(
    t4c8_instance: GPFInstance,
    tmp_path: pathlib.Path,
) -> None:
    t4c8_study(t4c8_instance, include_reference=True)
    expected = _reference_alleles(t4c8_instance.get_genotype_data("study"))

    _reannotate_instance_with_score_two(t4c8_instance, tmp_path)

    study = t4c8_instance.get_genotype_data("study")
    assert all(v.has_attribute("score_two") for v in study.query_variants())
    assert expected
    assert _reference_alleles(study) == expected


def test_reannotate_instance_dry_run_gets_explicit_work_dir(
    t4c8_instance: GPFInstance,
    tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    mocker: pytest_mock.MockerFixture,
) -> None:
    # GPFInstance.get_annotation_pipeline makes its work directory with
    # tempfile.mkdtemp.
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    t4c8_study(t4c8_instance)
    instance_path = pathlib.Path(t4c8_instance.dae_dir)
    spy = mocker.spy(
        ReannotateInstanceTool, "_is_study_annotation_up_to_date")

    # --dry-run loads only the study pipeline, in
    # _is_study_annotation_up_to_date, and runs no reannotation task.
    cli([
        "--dry-run",
        "--work-dir", str(tmp_path / "work"),
        "-i", str(instance_path / "gpf_instance.yaml"),
    ])

    # Each study gets its own subdirectory of the work directory of the tool.
    assert spy.call_count > 0
    for call in spy.call_args_list:
        study_id, _, study_work_dir = call.args
        assert study_work_dir != tmp_path / "work"
        assert study_work_dir.is_relative_to(tmp_path / "work")
        assert study_work_dir.name == study_id
    assert not [
        rec for rec in caplog.records
        if rec.name == "gain.annotation.annotation_factory"
        and "no `work_dir` passed" in rec.getMessage()
    ]
