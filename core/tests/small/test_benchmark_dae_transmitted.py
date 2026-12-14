# pylint: disable=C0116
"""Check that the DAE benchmark accepts a durable base revision."""
import importlib.util
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest

REPO = Path(__file__).resolve().parents[3]
SCRIPT = REPO / "scripts/benchmark_dae_transmitted.py"


def test_benchmark_accepts_a_base_sha_without_a_stack_branch(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    spec = importlib.util.spec_from_file_location("dae_benchmark", SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    benchmark = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(benchmark)
    monkeypatch.setattr(benchmark, "REPO", tmp_path)
    scratch = tmp_path / ".timing"
    scratch.mkdir()
    git = shutil.which("git")
    assert git is not None
    subprocess.run([git, "init", "--quiet", str(tmp_path)], check=True)
    subprocess.run([
        git, "-c", "user.name=Test", "-c", "user.email=test@example.com",
        "commit", "--quiet", "--allow-empty", "-m", "Fixture",
    ], cwd=tmp_path, check=True)
    base_sha = subprocess.check_output(
        [git, "rev-parse", "HEAD"], cwd=tmp_path, text=True,
    ).strip()

    def measure(command: list[str], **_kwargs: object) -> None:
        output = Path(command[command.index("--output") + 1])
        output.write_text(json.dumps({"seconds": 1.0, "checked_rows": 15}))

    with tempfile.TemporaryDirectory(dir=scratch) as root:
        output = Path(root) / "report.json"
        argv = [
            str(SCRIPT), "--base-core", str(Path(root) / "core"),
            "--base-ref", base_sha, "--output", str(output),
        ]
        with patch.object(sys, "argv", argv), \
                patch.object(benchmark, "subprocess", SimpleNamespace(
                    run=measure, check_output=subprocess.check_output,
                )):
            benchmark.main()

        report = json.loads(output.read_text())
    assert report["base_ref"] == base_sha
    assert report["base_sha"] == base_sha
    assert report["passed"] is True


def test_committed_benchmark_report_has_portable_module_paths() -> None:
    report = json.loads(SCRIPT.with_suffix(".json").read_text())

    paths = [
        path
        for side in report["runs"].values()
        for run in side
        for path in run["module_paths"].values()
    ]

    assert paths
    assert all(not Path(path).is_absolute() for path in paths)
