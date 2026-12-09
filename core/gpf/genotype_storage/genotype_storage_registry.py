import logging
import time
from collections.abc import Callable, Iterable, Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from copy import deepcopy
from typing import Any

from gpf.genotype_storage.genotype_storage import GenotypeStorage
from gpf.genotype_storage.retired_storage import check_retired_storage_type
from gpf.query_variants.query_runners import QueryResult, QueryRunner
from gpf.variants.family_variant import FamilyVariant
from gpf.variants.variant import SummaryVariant

logger = logging.getLogger(__name__)

# Allow the 1,000-row browser preview plus one row to detect truncation.
_MAX_BUFFERED_FAMILY_VARIANTS = 1_001


def _normalize_limit(limit: int | None) -> int | None:
    return limit if limit is not None and limit > 0 else None


_REGISTERED_GENOTYPE_STORAGE_FACTORIES: \
    dict[str, Callable[[dict[str, Any]], GenotypeStorage]] = {}
_EXTENTIONS_LOADED = False


def get_genotype_storage_factory(
        storage_type: str) -> Callable[[dict[str, Any]], GenotypeStorage]:
    """Find and return a factory function for creation of a storage type.

    If the specified storage type is not found, this function raises
    `ValueError` exception.

    :return: the genotype storage factory for the specified storage type.
    :raises ValueError: when can't find a genotype storage factory for the
        specified storage type.
    """
    check_retired_storage_type(storage_type)
    _load_genotype_storage_factory_plugins()
    if storage_type not in _REGISTERED_GENOTYPE_STORAGE_FACTORIES:
        raise ValueError(f"unsupported storage type: {storage_type}")
    return _REGISTERED_GENOTYPE_STORAGE_FACTORIES[storage_type]


def get_genotype_storage_types() -> list[str]:
    """Return the list of all registered genotype storage factory types."""
    _load_genotype_storage_factory_plugins()
    return list(_REGISTERED_GENOTYPE_STORAGE_FACTORIES.keys())


def register_genotype_storage_factory(
        storage_type: str,
        factory: Callable[[dict[str, Any]], GenotypeStorage]) -> None:
    """Register additional genotype storage factory.

    By default all genotype storage factories should be registered at
    the `[gpf.genotype_storage.factories]` entry point. All registered
    factories are loaded automatically. This function should be used if you
    want to bypass the entry point mechanism and register an additional
    genotype storage factory programmatically.
    """
    _load_genotype_storage_factory_plugins()
    if storage_type in _REGISTERED_GENOTYPE_STORAGE_FACTORIES:
        logger.warning("overwriting genotype storage type: %s", storage_type)
    _REGISTERED_GENOTYPE_STORAGE_FACTORIES[storage_type] = factory


def _load_genotype_storage_factory_plugins() -> None:
    # pylint: disable=global-statement
    global _EXTENTIONS_LOADED

    if _EXTENTIONS_LOADED:
        return
    # pylint: disable=import-outside-toplevel
    from importlib.metadata import entry_points
    discovered_entries = entry_points(group="gpf.genotype_storage.factories")

    for entry in discovered_entries:
        storage_type = entry.name
        factory = entry.load()
        if storage_type in _REGISTERED_GENOTYPE_STORAGE_FACTORIES:
            logger.warning(
                "overwriting genotype storage type: %s", storage_type)
        if hasattr(factory, "get_storage_types") and \
                storage_type not in factory.get_storage_types():
            raise ValueError("missmatch genotype storage types")

        _REGISTERED_GENOTYPE_STORAGE_FACTORIES[storage_type] = factory
    _EXTENTIONS_LOADED = True


class GenotypeStorageRegistry:
    """Registry for genotype storages.

    This class could accept genotype storages config from a GPF instance
    configuration and instantiate and register all genotype storages defined
    in this configuration. To do this, one could use
    :meth:`GenotypeStorageRegistry.register_storages_configs`.

    To create and register single genotype storage using its configuration
    you can use :meth:`GenotypeStorageRegistry.register_storage_config`.

    When you have already created an instance of genotype storage, you can use
    :meth:`GenotypeStorageRegistry.register_genotype_storage` to register
    it.
    """

    def __init__(self) -> None:
        self._genotype_storages: dict[str, GenotypeStorage] = {}
        self._default_genotype_storage: GenotypeStorage | None = None
        self.executor = ThreadPoolExecutor()

    def register_storage_config(
            self, storage_config: dict[str, Any]) -> GenotypeStorage:
        """Create a genotype storage using storage config and registers it."""
        storage_type = storage_config["storage_type"]
        storage_factory = get_genotype_storage_factory(storage_type)

        genotype_storage = storage_factory(storage_config)
        return self.register_genotype_storage(genotype_storage)

    def register_genotype_storage(
            self, storage: GenotypeStorage) -> GenotypeStorage:
        """Register a genotype storage instance."""
        if not isinstance(storage, GenotypeStorage):
            raise TypeError(
                f"trying to register object of type <{type(storage)}>"
                f" as genotype storage.")
        storage_id = storage.storage_id
        self._genotype_storages[storage_id] = storage
        return storage

    def register_default_storage(
            self, genotype_storage: GenotypeStorage) -> None:
        """Register a genotype storage and make it the default storage."""
        self.register_genotype_storage(genotype_storage)
        self._default_genotype_storage = genotype_storage

    def get_default_genotype_storage(self) -> GenotypeStorage:
        """Return the default genotype storage if one is defined.

        Otherwise, return None.
        """
        if self._default_genotype_storage is None:
            raise ValueError("default genotype storage not set")
        return self._default_genotype_storage

    def get_genotype_storage(self, storage_id: str) -> GenotypeStorage:
        """Return genotype storage with specified storage_id.

        If the method can not find storage with the specified ID, it will raise
        ValueError exception.
        """
        if storage_id is None:
            return self.get_default_genotype_storage()
        if storage_id not in self._genotype_storages:
            raise ValueError(f"unknown storage id: <{storage_id}>")
        return self._genotype_storages[storage_id]

    def get_all_genotype_storage_ids(self) -> list[str]:
        """Return list of all registered genotype storage IDs."""
        return list(self._genotype_storages.keys())

    def get_all_genotype_storages(self) -> list[GenotypeStorage]:
        """Return list of registered genotype storages."""
        return list(self._genotype_storages.values())

    def register_storages_configs(
            self, genotype_storages_config: dict[str, Any]) -> None:
        """Create and register all genotype storages defined in config.

        When defining a GPF instance, we specify a `genotype_storage` section
        in the configuration. If you pass this whole configuration section
        to this method, it will create and register all genotype storages
        defined in that configuration section.
        """
        for storage_config in genotype_storages_config["storages"]:
            self.register_storage_config(storage_config)
        default_storage_id = genotype_storages_config.get("default")
        if default_storage_id is not None:
            storage = self.get_genotype_storage(default_storage_id)
            self.register_default_storage(storage)

    def shutdown(self) -> None:
        for storage_id, storage in self._genotype_storages.items():
            logger.info("shutting down genotype storage %s", storage_id)
            storage.shutdown()

    def find_storage(self, study_id: str) -> GenotypeStorage:
        for storage in self._genotype_storages.values():
            if study_id not in storage.loaded_variants:
                continue
            return storage
        raise ValueError(f"{study_id} not found in registry!")

    def query_variants(
        self, study_kwargs: list[tuple[str, dict[str, Any]]],
        limit: int | None = None,
    ) -> Iterable[FamilyVariant]:
        """Query variants for the given of study ids and kwargs."""
        if not study_kwargs:
            return
        limits = {
            _normalize_limit(kwargs["limit"])
            for _, kwargs in study_kwargs if "limit" in kwargs
        }
        if len(limits) > 1:
            raise ValueError("Conflicting limit values across studies")
        limit = next(iter(limits), _normalize_limit(limit))

        unique_flags = {
            bool(kwargs["unique_family_variants"])
            for _, kwargs in study_kwargs if "unique_family_variants" in kwargs
        }
        if len(unique_flags) > 1:
            raise ValueError(
                "Conflicting unique_family_variants values across studies")
        unique_family_variants = next(iter(unique_flags), False)
        started = time.time()
        try:
            if (
                limit is not None
                and limit <= _MAX_BUFFERED_FAMILY_VARIANTS
                and len(study_kwargs) == 1
                and not unique_family_variants
            ):
                storage = self.find_storage(study_kwargs[0][0])
                if limit <= storage.MAX_FAMILY_QUERY_LIMIT:
                    runners = self._create_family_runners(study_kwargs, limit)
                    # Keep the first attempt private so an uncapped retry
                    # can replace it even if SQL returns a different order.
                    variants = list(self._iter_family_variants(
                        runners, limit, unique_family_variants=False))
                    if len(variants) == limit or not any(
                        runner.reached_raw_row_limit() for runner in runners
                    ):
                        yield from variants
                        return

            runners = self._create_family_runners(study_kwargs)
            if len(runners) == 0:
                return
            yield from self._iter_family_variants(
                runners, limit, unique_family_variants=unique_family_variants)
        except GeneratorExit:
            pass
        finally:
            elapsed = time.time() - started
            logger.debug("query variants elapsed: %.3f", elapsed)

    def _create_family_runners(
        self, study_kwargs: list[tuple[str, dict[str, Any]]],
        limit: int | None = None,
    ) -> list[QueryRunner]:
        """Create a family variants runner for each study that has one."""
        runners = []
        for study_id, kwargs in study_kwargs:
            storage = self.find_storage(study_id)
            runner = storage.create_runner(study_id, {**kwargs, "limit": limit})
            if runner is not None:
                runners.append(runner)
        return runners

    def _iter_family_variants(
        self, runners: list[QueryRunner], limit: int | None, *,
        unique_family_variants: bool,
    ) -> Iterator[FamilyVariant]:
        """Run the runners and yield their family variants."""
        variants_result = QueryResult(self.executor, runners)
        variants_result.start()

        index = 0
        seen = set()
        with closing(variants_result) as variants:
            for variant in variants:
                if variant is None:
                    continue

                if unique_family_variants:
                    fvuid = variant.fvuid
                    if fvuid in seen:
                        continue
                    seen.add(fvuid)

                yield variant
                index += 1
                if limit is not None and index >= limit:
                    break

    def query_summary_variants(
        self, study_ids: list[str], kwargs: dict[str, Any],
        limit: int | None = None,
    ) -> Iterable[SummaryVariant]:
        """Query summary variants for the given of study ids and kwargs."""
        limit = _normalize_limit(kwargs.get("limit", limit))
        started = time.time()
        single_study = len(study_ids) == 1
        # A cap is safe for one study whose runner emits each summary ID once.
        backend_limits: tuple[int | None, ...] = (None,)
        if limit is not None and single_study:
            storage = self.find_storage(study_ids[0])
            if limit <= storage.MAX_UNIQUE_SUMMARY_LIMIT:
                backend_limits = (limit, None)

        for backend_limit in backend_limits:
            runners = self._create_summary_runners(
                study_ids, {**kwargs, "limit": backend_limit})
            query = QueryResult(self.executor, runners)
            query.start()
            variants = self._collect_summary_variants(
                query, limit, stop_at_limit=single_study)
            if len(variants) == limit or not any(
                runner.reached_raw_row_limit() for runner in runners
            ):
                break

        elapsed = time.time() - started
        logger.info(
            "processing studies %s elapsed: %.3f",
            study_ids, elapsed)

        yield from variants.values()

    def _create_summary_runners(
        self, study_ids: list[str], kwargs: dict[str, Any],
    ) -> list[QueryRunner]:
        """Create a summary variants runner for each study that has one."""
        runners = []
        for study_id in study_ids:
            storage = self.find_storage(study_id)
            runner = storage.create_summary_runner(study_id, kwargs)
            if runner is not None:
                runners.append(runner)
        return runners

    @staticmethod
    def _merge_summary_variant(
        existing: SummaryVariant, variant: SummaryVariant,
    ) -> None:
        """Merge the attributes of corresponding alternate alleles."""
        variant.update_attributes({
            "family_variants_count": [
                left + right if left is not None and right is not None else None
                for left, right in zip(
                    existing.get_attribute("family_variants_count"),
                    variant.get_attribute("family_variants_count"),
                    strict=True)
            ],
            "seen_in_status": [
                (left or 0) | (right or 0)
                if left is not None or right is not None else None
                for left, right in zip(
                    existing.get_attribute("seen_in_status"),
                    variant.get_attribute("seen_in_status"), strict=True)
            ],
            "seen_as_denovo": [
                left or right for left, right in zip(
                    existing.get_attribute("seen_as_denovo"),
                    variant.get_attribute("seen_as_denovo"), strict=True)
            ],
        })

    def _collect_summary_variants(
        self, query: QueryResult, limit: int | None, *, stop_at_limit: bool,
    ) -> dict[str, SummaryVariant]:
        """Collect the summary variants of a query and merge duplicates."""
        variants: dict[str, SummaryVariant] = {}
        with closing(query) as variants_result:
            for v in variants_result:
                if v is None:
                    continue

                if v.svuid in variants:
                    # A storage may reuse its summary across queries.
                    v = deepcopy(v)
                    self._merge_summary_variant(variants[v.svuid], v)
                elif limit is not None and len(variants) >= limit:
                    continue

                variants[v.svuid] = v
                if stop_at_limit and len(variants) == limit:
                    break
        return variants
