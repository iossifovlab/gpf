import argparse
import logging
from typing import Any

from gpf.duckdb_storage.duckdb_storage_config import (
    parse_duckdb_config,
)
from gpf.gpf_instance.adjustments.adjust_command import AdjustmentsCommand

logger = logging.getLogger(__name__)


class AdjustDuckDbStorageCommand(AdjustmentsCommand):
    """Adjusts impala storage."""

    def __init__(
        self, instance_dir: str, storage_id: str,
        **adjustments: str | bool,
    ) -> None:
        super().__init__(instance_dir)
        self.storage_id = storage_id
        self.adjustments = adjustments

    def execute(self) -> None:
        storage = self._find_storage()
        storage_config = parse_duckdb_config(storage).model_dump()

        for key, value in self.adjustments.items():
            if key not in storage_config:
                continue
            if self._is_checked_key(key, value, storage_config):
                continue
            cleaned = self._clean_value(value)
            if cleaned is None:
                continue
            storage[key] = cleaned
        parse_duckdb_config(storage)

    def _find_storage(self) -> Any:
        """Return the first storage with the ID of the command."""
        storages = self.config["genotype_storage"]["storages"]
        storage = None
        for current in storages:
            if current["id"] == self.storage_id:
                storage = current
                break

        if storage is None:
            logger.error(
                "unable to find storage (%s) in instance at %s",
                self.storage_id, self.instance_dir)
            raise ValueError(f"unable to find storage {self.storage_id}")
        return storage

    def _is_checked_key(
        self, key: str, value: Any, storage_config: dict[str, Any],
    ) -> bool:
        """Check the keys `storage_id` and `storage_type`.

        Return True when the key is one of the two and its value matches.
        Raise ValueError when the value does not match.
        """
        if key == "storage_id":
            if value != self.storage_id:
                logger.error(
                    "storage id (%s) does not match "
                    "storage id in config (%s)",
                    value, self.storage_id)
                raise ValueError(
                    f"storage id ({value}) does not match "
                    f"storage id in config ({self.storage_id})")
            return True
        if key == "storage_type":
            if value != storage_config["storage_type"]:
                logger.error(
                    "storage type (%s) does not match "
                    "storage type in config (%s)",
                    value, storage_config["storage_type"])
                raise ValueError(
                    f"storage type ({value}) does not match "
                    f"storage type in config "
                    f"({storage_config['storage_type']})")
            return True
        return False

    @staticmethod
    def _clean_value(value: Any) -> Any:
        """Strip a string value. Return None when the value is skipped."""
        if value is None:
            return None
        if isinstance(value, str):
            value = value.strip()
        if value == "":
            return None
        return value

    @staticmethod
    def add_arguments(parser: argparse.ArgumentParser) -> None:
        """Add arguments to parser."""
        parser.add_argument(
            "--storage-id",
            type=str,
            required=True,
            help="DuckDb storage id",
        )
        parser.add_argument(
            "--read-only",
            action=argparse.BooleanOptionalAction,
            help="Set read only mode",
        )
        parser.add_argument(
            "--memory-limit",
            type=str,
            help="Set memory limit",
        )
        parser.add_argument(
            "--db",
            type=str,
            help="Set duckdb database file",
        )
        parser.add_argument(
            "--bucket-url",
            type=str,
            help="Set S3 bucket URL",
        )
        parser.add_argument(
            "--endpoint-url",
            type=str,
            help="Set S3 endpoint URL",
        )
        parser.add_argument(
            "--base-dir",
            type=str,
            help="Set base directory",
        )
