import logging
import time
from collections.abc import Callable, Iterable, Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from typing import Any

from gpf.genotype_storage.genotype_storage import GenotypeStorage
from gpf.query_variants.query_runners import QueryResult, QueryRunner
from gpf.variants.family_variant import FamilyVariant
from gpf.variants.variant import SummaryVariant

logger = logging.getLogger(__name__)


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
        if not len(study_kwargs) > 0:
            return
        runners = self._create_family_runners(study_kwargs)

        kwargs = study_kwargs[0][1]

        unique_family_variants = bool(kwargs.get("unique_family_variants"))
        limit = kwargs.get("limit", limit)

        started = time.time()
        try:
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
    ) -> list[QueryRunner]:
        """Create a family variants runner for each study that has one."""
        runners = []
        for study_id, kwargs in study_kwargs:
            storage = self.find_storage(study_id)
            runner = storage.create_runner(study_id, kwargs)
            if runner is not None:
                runners.append(runner)
        return runners

    def _iter_family_variants(
        self, runners: list[QueryRunner], limit: int | None, *,
        unique_family_variants: bool,
    ) -> Iterator[FamilyVariant]:
        """Run the runners and yield their family variants."""
        variants_result = QueryResult(
            self.executor, runners, limit=limit)
        variants_result.start()

        index = 0
        seen = set()
        with closing(variants_result) as variants:
            for variant in variants:
                if variant is None:
                    continue

                fvuid = variant.fvuid
                if unique_family_variants and fvuid in seen:
                    continue
                seen.add(fvuid)

                index += 1
                if limit and index > limit:
                    break

                yield variant

    def query_summary_variants(
        self, study_ids: list[str], kwargs: dict[str, Any],
        limit: int | None = None,
    ) -> Iterable[SummaryVariant]:
        """Query summary variants for the given of study ids and kwargs."""
        runners = self._create_summary_runners(study_ids, kwargs)
        limit = kwargs.get("limit", limit)
        query = QueryResult(
            self.executor, runners, limit=limit)

        started = time.time()
        query.start()
        variants = self._collect_summary_variants(query, limit)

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
    def _merge_summary_variant(existing: Any, variant: Any) -> bool:
        """Merge the attributes of a stored variant into a new variant.

        Return `False` when the stored variant has no family variants
        count. Then the caller keeps the stored variant.
        """
        fv_count = existing.get_attribute("family_variants_count")[0]
        if fv_count is None:
            return False
        fv_count += variant.get_attribute("family_variants_count")[0]
        seen_in_status = \
            existing.get_attribute("seen_in_status")[0] | \
            variant.get_attribute("seen_in_status")[0]
        seen_as_denovo = \
            existing.get_attribute("seen_as_denovo")[0] or \
            variant.get_attribute("seen_as_denovo")[0]
        variant.update_attributes({
            "family_variants_count": [fv_count],
            "seen_in_status": [seen_in_status],
            "seen_as_denovo": [seen_as_denovo],
        })
        return True

    def _collect_summary_variants(
        self, query: QueryResult, limit: int | None,
    ) -> dict[str, Any]:
        """Collect the summary variants of a query and merge duplicates."""
        variants: dict[str, Any] = {}
        with closing(query) as variants_result:
            for v in variants_result:
                if v is None:
                    continue

                if v.svuid in variants and \
                        not self._merge_summary_variant(variants[v.svuid], v):
                    continue

                variants[v.svuid] = v
                if limit and len(variants) >= limit:
                    break
        return variants
