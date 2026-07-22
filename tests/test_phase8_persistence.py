"""Preset, history, SQLite, export, and cache integration tests."""

from __future__ import annotations

import json
import sqlite3
from datetime import timedelta
from pathlib import Path
from uuid import UUID

import pytest

from stock_screener.application.exports import ExportService
from stock_screener.application.filters import FilterService
from stock_screener.application.history import HistoryService
from stock_screener.application.presets import PresetService
from stock_screener.domain.credentials import SecretValue
from stock_screener.domain.errors import (
    ExportWriteError,
    HistoryNotFoundError,
    InvalidNameError,
    PersistenceError,
    PresetNotFoundError,
    ResultsNotAvailableError,
)
from stock_screener.domain.persistence import CacheCategory, ResultOrigin
from stock_screener.filters.registry import create_metric_registry
from stock_screener.providers.demo import DemoProvider
from stock_screener.security.redaction import REDACTION_MARKER, RedactingResultSanitizer
from stock_screener.storage.exports import AtomicExportWriter
from stock_screener.storage.repositories import (
    MemoryProviderCache,
    MemoryResearchRepository,
    SqliteProviderCache,
    SqliteResearchRepository,
)
from stock_screener.strategies import create_strategy_registry
from tests.helpers import FixedClock
from tests.phase8_helpers import PHASE8_NOW, demo_result, demo_result_state


class MutableClock:
    """Test clock whose value can cross a cache expiry boundary."""

    def __init__(self) -> None:
        self.value = PHASE8_NOW

    def now(self):  # type: ignore[no-untyped-def]
        return self.value


def test_preset_round_trip_update_and_traversal_rejection() -> None:
    repository = MemoryResearchRepository()
    service = PresetService(
        repository,
        create_strategy_registry(),
        create_metric_registry(),
        FixedClock(PHASE8_NOW),
        uuid_factory=lambda: UUID("aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"),
    )
    state = demo_result_state()
    state = FilterService(create_metric_registry()).add(state, ("price", ">", "1")).state

    first = service.save(state, "My Screen")
    second = service.save(state, "my screen")
    loaded, preset = service.load(state.with_view(columns=("price",)), "MY SCREEN")

    assert first.replaced is False
    assert second.replaced is True
    assert len(service.list()) == 1
    assert preset.preset_id == first.preset.preset_id
    assert loaded.active_columns == state.active_columns
    assert loaded.active_filters[0].metric_name == "price"
    assert loaded.last_screening_result is None
    assert service.delete("my screen").name == "My Screen"
    with pytest.raises(InvalidNameError):
        service.save(state, "../escape")
    with pytest.raises(PresetNotFoundError):
        service.get("missing")


def test_history_snapshot_is_distinct_from_rerun_configuration() -> None:
    repository = MemoryResearchRepository()
    service = HistoryService(repository)
    result = demo_result()
    record = service.record(result, DemoProvider().capabilities())

    snapshot_state, loaded = service.load_snapshot(demo_result_state(), str(record.run_id)[:8])
    rerun_state, source = service.rerun_state(snapshot_state, str(record.run_id))

    assert loaded == source == record
    assert snapshot_state.result_origin is ResultOrigin.HISTORICAL
    assert snapshot_state.historical_run_id == result.run_id
    assert snapshot_state.last_screening_result == result
    assert rerun_state.last_screening_result is None
    assert rerun_state.active_provider_id == "demo"
    assert service.delete(str(record.run_id)).run_id == result.run_id
    with pytest.raises(HistoryNotFoundError):
        service.get(str(record.run_id))


def test_sqlite_research_repository_round_trips_typed_records(tmp_path: Path) -> None:
    memory = MemoryResearchRepository()
    preset_service = PresetService(
        memory,
        create_strategy_registry(),
        create_metric_registry(),
        FixedClock(PHASE8_NOW),
        uuid_factory=lambda: UUID("bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"),
    )
    preset = preset_service.save(demo_result_state(), "SQLite Preset").preset
    history = HistoryService(memory).record(demo_result(), DemoProvider().capabilities())
    repository = SqliteResearchRepository(tmp_path / "research.sqlite3")

    assert repository.save_preset(preset) is False
    repository.save_history(history)

    assert repository.get_preset("sqlite preset") == preset
    assert repository.get_history(str(history.run_id)[:8]) == history
    assert repository.delete_preset("SQLITE PRESET") is True
    assert repository.delete_history(str(history.run_id)) is True


def test_corrupt_research_store_is_preserved_and_fails_closed(tmp_path: Path) -> None:
    path = tmp_path / "research.sqlite3"
    path.write_bytes(b"not sqlite")

    with pytest.raises(PersistenceError):
        SqliteResearchRepository(path).list_presets()

    assert path.read_bytes() == b"not sqlite"


def test_corrupt_research_payload_fails_closed_without_replacing_database(
    tmp_path: Path,
) -> None:
    path = tmp_path / "research.sqlite3"
    memory = MemoryResearchRepository()
    preset = (
        PresetService(
            memory,
            create_strategy_registry(),
            create_metric_registry(),
            FixedClock(PHASE8_NOW),
            uuid_factory=lambda: UUID("cccccccc-cccc-cccc-cccc-cccccccccccc"),
        )
        .save(demo_result_state(), "Corrupt Me")
        .preset
    )
    repository = SqliteResearchRepository(path)
    repository.save_preset(preset)
    with sqlite3.connect(path) as connection:
        connection.execute("UPDATE presets SET payload = ?", ("not-json",))
        connection.commit()

    with pytest.raises(PersistenceError):
        repository.get_preset("Corrupt Me")

    assert path.exists()


def test_csv_and_json_exports_preserve_nulls_provenance_and_formula_defense(
    tmp_path: Path,
) -> None:
    result = demo_result()
    first = result.matches[0]
    dangerous_identity = first.stock.identity.model_copy(update={"name": " =2+2"})
    dangerous_stock = first.stock.model_copy(update={"identity": dangerous_identity})
    dangerous_match = first.model_copy(update={"stock": dangerous_stock})
    result = result.model_copy(update={"matches": (dangerous_match, *result.matches[1:])})
    service = ExportService(AtomicExportWriter(tmp_path), FixedClock(PHASE8_NOW), "0.8.0")

    csv_receipt = service.save(
        result, "csv", "screen", columns=("exchange", "price", "trailing_pe")
    )
    json_receipt = service.save(result, "json", "screen", columns=("price", "trailing_pe"))

    csv_text = csv_receipt.path.read_text(encoding="utf-8-sig")
    document = json.loads(json_receipt.path.read_text(encoding="utf-8"))
    assert "price__source_provider" in csv_text
    assert "exchange__source_provider" in csv_text
    assert "XNAS,demo,,AVAILABLE" in csv_text
    assert "price__as_of" in csv_text
    assert "trailing_pe__status" in csv_text
    assert "' =2+2" in csv_text
    assert document["schema_version"] == 1
    assert document["run"]["provider_id"] == "demo"
    assert document["run"]["columns"] == ["price", "trailing_pe"]
    assert any(
        observation["value"] is None
        for row in document["results"]
        for observation in row["observations"].values()
    )
    assert "api_key" not in json_receipt.path.read_text(encoding="utf-8").casefold()


def test_export_rejects_traversal_and_leaves_no_partial_file(tmp_path: Path) -> None:
    result = demo_result()

    def fail_replace(source: Path, target: Path) -> None:
        del source, target
        raise OSError

    with pytest.raises(InvalidNameError):
        ExportService(AtomicExportWriter(tmp_path), FixedClock(), "0.8.0").save(
            result, "json", "../escape"
        )
    with pytest.raises(ResultsNotAvailableError):
        ExportService(AtomicExportWriter(tmp_path), FixedClock(), "0.8.0").save(None, "json", None)
    with pytest.raises(ExportWriteError):
        ExportService(AtomicExportWriter(tmp_path), FixedClock(), "0.8.0").save(
            result, "xml", "bad"
        )
    with pytest.raises(ExportWriteError):
        ExportService(
            AtomicExportWriter(tmp_path, replace=fail_replace),
            FixedClock(),
            "0.8.0",
        ).save(result, "json", "atomic")

    assert not (tmp_path / "atomic.json").exists()
    assert not tuple(tmp_path.glob("*.tmp"))


def test_export_default_name_and_existing_target_protection(tmp_path: Path) -> None:
    result = demo_result()
    service = ExportService(AtomicExportWriter(tmp_path), FixedClock(), "0.8.0")

    receipt = service.save(result, "json", None)

    assert receipt.path.name == f"screening-{str(result.run_id)[:8]}.json"
    with pytest.raises(ExportWriteError):
        service.save(result, "json", None)


def test_result_redaction_precedes_history_and_export_sinks(tmp_path: Path) -> None:
    canary = "phase8-result-secret-canary-12345"
    result = demo_result()
    first = result.matches[0]
    identity = first.stock.identity.model_copy(update={"name": canary})
    match = first.model_copy(
        update={"stock": first.stock.model_copy(update={"identity": identity})}
    )
    leaked = result.model_copy(
        update={
            "matches": (match, *result.matches[1:]),
            "diagnostics": (f"api_key={canary} Bearer {canary}",),
        }
    )

    sanitized = RedactingResultSanitizer().sanitize(
        leaked,
        credentials=(SecretValue(canary),),
    )
    history = HistoryService(MemoryResearchRepository()).record(
        sanitized,
        DemoProvider().capabilities(),
    )
    receipt = ExportService(
        AtomicExportWriter(tmp_path),
        FixedClock(PHASE8_NOW),
        "0.8.0",
    ).save(sanitized, "json", "redacted")

    persisted = history.model_dump_json()
    exported = receipt.path.read_text(encoding="utf-8")
    assert canary not in persisted
    assert canary not in exported
    assert REDACTION_MARKER in persisted
    assert REDACTION_MARKER in exported


def test_cache_expiration_clear_and_corruption_recovery(tmp_path: Path) -> None:
    clock = MutableClock()
    path = tmp_path / "provider-cache.sqlite3"
    cache = SqliteProviderCache(path, clock)
    record = demo_result().matches[0].stock
    schema = "fmp-normalized-v1:price:statements=False:history=False"

    cache.put("demo", record.identity.symbol, schema, record)
    assert cache.get("demo", record.identity.symbol, schema) == record
    clock.value += timedelta(minutes=6)
    assert cache.get("demo", record.identity.symbol, schema) is None
    assert cache.status().expired_entries == 1
    assert cache.clear(CacheCategory.CURRENT_QUOTE) == 1

    path.write_bytes(b"corrupt cache")
    recovered = SqliteProviderCache(path, clock).status()
    assert recovered.recovered_corruption is True
    assert recovered.total_entries == 0
    assert tuple(tmp_path.glob("provider-cache.sqlite3.corrupt-*"))


def test_cache_categories_and_constructor_validation(tmp_path: Path) -> None:
    clock = MutableClock()
    cache = SqliteProviderCache(tmp_path / "categories.sqlite3", clock)
    record = demo_result().matches[0].stock
    statements = "v:price:statements=True:history=False"
    history = "v:price:statements=False:history=True"
    ratios = "v:roe:statements=False:history=False"

    cache.put("demo", "STAT", statements, record)
    cache.put("demo", "HIST", history, record)
    cache.put("demo", "RATIO", ratios, record)
    status = cache.status()

    assert status.total_entries == 3
    assert cache.clear(CacheCategory.FINANCIAL_STATEMENTS) == 1
    assert cache.clear(CacheCategory.HISTORICAL_PRICES) == 1
    assert cache.clear() == 1
    with pytest.raises(ValueError):
        SqliteProviderCache(
            tmp_path / "bad.sqlite3",
            clock,
            ttls={CacheCategory.CURRENT_QUOTE: timedelta(0)},
        )


def test_normalized_universe_cache_round_trip_and_memory_clear_scope(tmp_path: Path) -> None:
    clock = MutableClock()
    identity = demo_result().matches[0].stock.identity
    sqlite_cache = SqliteProviderCache(tmp_path / "resources.sqlite3", clock)

    sqlite_cache.put_universe("demo", "all", "demo-v1", (identity,))

    assert sqlite_cache.get_universe("demo", "all", "demo-v1") == (identity,)
    assert sqlite_cache.status().total_entries == 1
    assert sqlite_cache.clear(CacheCategory.SECURITY_UNIVERSE) == 1

    memory_cache = MemoryProviderCache()
    record = demo_result().matches[0].stock
    quote_schema = "v:price:statements=False:history=False"
    ratio_schema = "v:roe:statements=False:history=False"
    memory_cache.put("demo", "QUOTE", quote_schema, record)
    memory_cache.put("demo", "RATIO", ratio_schema, record)

    assert memory_cache.clear(CacheCategory.RATIOS) == 1
    assert memory_cache.get("demo", "QUOTE", quote_schema) == record
    assert memory_cache.get("demo", "RATIO", ratio_schema) is None
