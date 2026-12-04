# pylint: disable=W0621,C0114,C0116,W0212,W0613,C0115
import argparse
import logging

import pytest

from gpf.pedigrees.loader import FamiliesLoader
from gpf.variants_loaders.cnv.loader import CNVLoader
from gpf.variants_loaders.dae.loader import DaeTransmittedLoader, DenovoLoader
from gpf.variants_loaders.raw.loader import CLIArgument, CLILoader
from gpf.variants_loaders.vcf.loader import VcfLoader

LOGGER_NAME = "gpf.variants_loaders.raw.loader"


class SixArgumentsLoader(CLILoader):
    @classmethod
    def _arguments(cls) -> list[CLIArgument]:
        return [
            CLIArgument("positional"),
            CLIArgument("--alpha"),
            CLIArgument("--beta", default_value="b"),
            CLIArgument("--flag", has_value=False),
            CLIArgument("--gamma", default_value="g"),
            CLIArgument("--raw-one", raw=True),
        ]


class OneArgumentLoader(CLILoader):
    @classmethod
    def _arguments(cls) -> list[CLIArgument]:
        return [CLIArgument("--a")]


def test_base_cli_loader_has_no_arguments() -> None:
    assert CLILoader.build_cli_arguments({"a": 1}) == ""


def test_builds_options_in_order_of_arguments() -> None:
    params = {
        "positional": "p",
        "alpha": "A",
        "beta": "B",
        "flag": False,
        "gamma": None,
        "raw_one": "\t",
    }

    result = SixArgumentsLoader.build_cli_arguments(params)

    assert result == '--alpha "A" --beta "B" --flag --raw-one "\\t"'


def test_value_equal_to_default_is_dropped() -> None:
    assert SixArgumentsLoader.build_cli_arguments({"beta": "b"}) == ""


def test_none_value_is_dropped_even_with_default() -> None:
    assert SixArgumentsLoader.build_cli_arguments({"gamma": None}) == ""


def test_empty_params_give_empty_text() -> None:
    assert SixArgumentsLoader.build_cli_arguments({}) == ""


def test_non_string_value_is_quoted() -> None:
    assert SixArgumentsLoader.build_cli_arguments({"alpha": 5}) == \
        '--alpha "5"'


def test_flag_without_value_is_emitted_for_false() -> None:
    assert SixArgumentsLoader.build_cli_arguments({"flag": False}) == \
        "--flag"


def test_order_follows_arguments_not_params() -> None:
    result = SixArgumentsLoader.build_cli_arguments(
        {"gamma": "x", "alpha": "y"})

    assert result == '--alpha "y" --gamma "x"'


def test_logs_each_argument_and_the_result(
    caplog: pytest.LogCaptureFixture,
) -> None:
    with caplog.at_level(logging.INFO, logger=LOGGER_NAME):
        SixArgumentsLoader.build_cli_arguments({"alpha": "A"})

    messages = [
        record.getMessage() for record in caplog.records
        if record.name == LOGGER_NAME
    ]
    assert messages == [
        "adding to CLI arguments: positional (ArgumentType.ARGUMENT)",
        "adding to CLI arguments: --alpha (ArgumentType.OPTION)",
        "adding to CLI arguments: --beta (ArgumentType.OPTION)",
        "adding to CLI arguments: --flag (ArgumentType.OPTION)",
        "adding to CLI arguments: --gamma (ArgumentType.OPTION)",
        "adding to CLI arguments: --raw-one (ArgumentType.OPTION)",
        'result CLI arguments: --alpha "A"',
    ]


def test_argument_added_to_instance_is_ignored() -> None:
    loader = OneArgumentLoader()
    loader._add_argument(CLIArgument("--b"))

    result = loader.build_cli_arguments({"a": "1", "b": "2"})

    assert result == '--a "1"'


@pytest.mark.parametrize("loader_class", [
    FamiliesLoader,
    VcfLoader,
    DenovoLoader,
    DaeTransmittedLoader,
    CNVLoader,
])
def test_loader_cli_defaults_give_empty_text(
    loader_class: type[CLILoader],
) -> None:
    assert loader_class.build_cli_arguments(
        loader_class.cli_defaults()) == ""


FAMILIES_FLAG_TEXT = (
    '--ped-no-role "True" --ped-tags "False" '
    '--ped-no-tags "False" --ped-sep ","'
)


def test_families_loader_quotes_flag_values() -> None:
    params = {"ped_no_role": True, "ped_tags": False, "ped_sep": ","}

    result = FamiliesLoader.build_cli_arguments(params)

    assert result == FAMILIES_FLAG_TEXT


def test_families_loader_parser_rejects_quoted_flag_values(
    capsys: pytest.CaptureFixture[str],
) -> None:
    parser = argparse.ArgumentParser()
    FamiliesLoader.cli_arguments(parser, options_only=True)

    with pytest.raises(SystemExit) as excinfo:
        parser.parse_args(FAMILIES_FLAG_TEXT.replace('"', "").split())

    assert excinfo.value.code == 2
    assert "error: unrecognized arguments: True False False" in \
        capsys.readouterr().err
