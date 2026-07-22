"""Transactional SQLite and deterministic memory repositories for Phase 8."""

from __future__ import annotations

import json
import os
import sqlite3
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal, DecimalException
from enum import Enum
from pathlib import Path
from threading import RLock
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ValidationError

from stock_screener.domain.errors import PersistenceError
from stock_screener.domain.market_data import FinancialStatementSnapshot, HistoricalPriceSeries
from stock_screener.domain.persistence import (
    CacheCategory,
    CacheCategoryStatus,
    CachedHistory,
    CachedStatements,
    CachedUniverse,
    CacheStatus,
    HistoryRecord,
    PresetRecord,
)
from stock_screener.domain.stocks import SecurityIdentity, StockRecord
from stock_screener.security.filesystem import (
    restrict_directory_to_owner,
    restrict_file_to_owner,
)
from stock_screener.utilities.clock import Clock

RESEARCH_SCHEMA_VERSION = 1
CACHE_SCHEMA_VERSION = 1
DEFAULT_CACHE_TTLS: Mapping[CacheCategory, timedelta] = {
    CacheCategory.SECURITY_UNIVERSE: timedelta(hours=24),
    CacheCategory.COMPANY_PROFILE: timedelta(days=7),
    CacheCategory.FINANCIAL_STATEMENTS: timedelta(hours=24),
    CacheCategory.RATIOS: timedelta(hours=24),
    CacheCategory.HISTORICAL_PRICES: timedelta(hours=24),
    CacheCategory.CURRENT_QUOTE: timedelta(minutes=5),
}


class MemoryResearchRepository:
    """In-memory preset/history repository used by deterministic demo and tests."""

    def __init__(self) -> None:
        self._presets: dict[str, PresetRecord] = {}
        self._history: dict[str, HistoryRecord] = {}

    def list_presets(self) -> tuple[PresetRecord, ...]:
        return tuple(sorted(self._presets.values(), key=lambda item: item.name.casefold()))

    def get_preset(self, name: str) -> PresetRecord | None:
        return self._presets.get(name.casefold())

    def save_preset(self, preset: PresetRecord) -> bool:
        key = preset.name.casefold()
        replaced = key in self._presets
        self._presets[key] = preset
        return replaced

    def delete_preset(self, name: str) -> bool:
        return self._presets.pop(name.casefold(), None) is not None

    def list_history(self) -> tuple[HistoryRecord, ...]:
        return tuple(
            sorted(
                self._history.values(),
                key=lambda item: item.result_snapshot.completed_at,
                reverse=True,
            )
        )

    def get_history(self, run_id: str) -> HistoryRecord | None:
        matches = [item for key, item in self._history.items() if key.startswith(run_id.casefold())]
        return matches[0] if len(matches) == 1 else None

    def save_history(self, record: HistoryRecord) -> None:
        self._history[str(record.run_id).casefold()] = record

    def delete_history(self, run_id: str) -> bool:
        record = self.get_history(run_id)
        if record is None:
            return False
        del self._history[str(record.run_id).casefold()]
        return True


class SqliteResearchRepository:
    """Lazy transactional preset/history repository that fails closed on corruption."""

    def __init__(self, path: Path) -> None:
        self._path = path
        self._lock = RLock()

    def list_presets(self) -> tuple[PresetRecord, ...]:
        rows = self._read_all("SELECT payload FROM presets ORDER BY name_key")
        return tuple(self._preset(row[0]) for row in rows)

    def get_preset(self, name: str) -> PresetRecord | None:
        row = self._read_one("SELECT payload FROM presets WHERE name_key = ?", (name.casefold(),))
        return self._preset(row[0]) if row is not None else None

    def save_preset(self, preset: PresetRecord) -> bool:
        key = preset.name.casefold()
        with self._connection() as connection:
            exists = connection.execute(
                "SELECT 1 FROM presets WHERE name_key = ?", (key,)
            ).fetchone()
            connection.execute(
                "INSERT INTO presets(name_key, payload) VALUES(?, ?) "
                "ON CONFLICT(name_key) DO UPDATE SET payload = excluded.payload",
                (key, _model_json(preset)),
            )
        return exists is not None

    def delete_preset(self, name: str) -> bool:
        with self._connection() as connection:
            cursor = connection.execute(
                "DELETE FROM presets WHERE name_key = ?", (name.casefold(),)
            )
        return cursor.rowcount == 1

    def list_history(self) -> tuple[HistoryRecord, ...]:
        rows = self._read_all("SELECT payload FROM history ORDER BY completed_at DESC")
        return tuple(self._history_record(row[0]) for row in rows)

    def get_history(self, run_id: str) -> HistoryRecord | None:
        rows = self._read_all(
            "SELECT payload FROM history WHERE run_id LIKE ? ORDER BY run_id LIMIT 2",
            (f"{run_id.casefold()}%",),
        )
        return self._history_record(rows[0][0]) if len(rows) == 1 else None

    def save_history(self, record: HistoryRecord) -> None:
        with self._connection() as connection:
            connection.execute(
                "INSERT OR REPLACE INTO history(run_id, completed_at, payload) VALUES(?, ?, ?)",
                (
                    str(record.run_id).casefold(),
                    record.result_snapshot.completed_at.isoformat(),
                    _model_json(record),
                ),
            )

    def delete_history(self, run_id: str) -> bool:
        record = self.get_history(run_id)
        if record is None:
            return False
        with self._connection() as connection:
            cursor = connection.execute(
                "DELETE FROM history WHERE run_id = ?", (str(record.run_id).casefold(),)
            )
        return cursor.rowcount == 1

    @contextmanager
    def _connection(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            connection: sqlite3.Connection | None = None
            try:
                self._path.parent.mkdir(parents=True, exist_ok=True)
                restrict_directory_to_owner(self._path.parent)
                connection = sqlite3.connect(self._path, timeout=5)
                restrict_file_to_owner(self._path)
                connection.execute("PRAGMA foreign_keys = ON")
                check = connection.execute("PRAGMA quick_check").fetchone()
                if check is None or check[0] != "ok":
                    raise PersistenceError(corrupt=True)
                self._initialize(connection)
                yield connection
                connection.commit()
            except PersistenceError:
                if connection is not None:
                    connection.rollback()
                raise
            except sqlite3.DatabaseError as error:
                if connection is not None:
                    connection.rollback()
                raise PersistenceError(corrupt=True) from error
            except OSError as error:
                if connection is not None:
                    connection.rollback()
                raise PersistenceError from error
            finally:
                if connection is not None:
                    connection.close()

    @staticmethod
    def _initialize(connection: sqlite3.Connection) -> None:
        version = int(connection.execute("PRAGMA user_version").fetchone()[0])
        if version not in {0, RESEARCH_SCHEMA_VERSION}:
            raise PersistenceError(corrupt=True)
        connection.executescript(
            "CREATE TABLE IF NOT EXISTS presets("
            "name_key TEXT PRIMARY KEY, payload TEXT NOT NULL);"
            "CREATE TABLE IF NOT EXISTS history("
            "run_id TEXT PRIMARY KEY, completed_at TEXT NOT NULL, payload TEXT NOT NULL);"
            f"PRAGMA user_version = {RESEARCH_SCHEMA_VERSION};"
        )

    def _read_all(self, query: str, parameters: tuple[str, ...] = ()) -> list[tuple[str, ...]]:
        try:
            with self._connection() as connection:
                return list(connection.execute(query, parameters).fetchall())
        except sqlite3.DatabaseError as error:
            raise PersistenceError(corrupt=True) from error

    def _read_one(self, query: str, parameters: tuple[str, ...]) -> tuple[str, ...] | None:
        rows = self._read_all(query, parameters)
        return rows[0] if rows else None

    @staticmethod
    def _preset(payload: str) -> PresetRecord:
        try:
            return _load_model_json(payload, PresetRecord)
        except (ValidationError, ValueError, TypeError, DecimalException) as error:
            raise PersistenceError(corrupt=True) from error

    @staticmethod
    def _history_record(payload: str) -> HistoryRecord:
        try:
            return _load_model_json(payload, HistoryRecord)
        except (ValidationError, ValueError, TypeError, DecimalException) as error:
            raise PersistenceError(corrupt=True) from error


class MemoryProviderCache:
    """Deterministic no-disk cache maintenance adapter for demo and tests."""

    def __init__(self) -> None:
        self._records: dict[tuple[str, str, str], StockRecord] = {}
        self._universes: dict[tuple[str, str, str], tuple[SecurityIdentity, ...]] = {}
        self._statements: dict[tuple[str, str, str], tuple[FinancialStatementSnapshot, ...]] = {}
        self._histories: dict[tuple[str, str, str], HistoricalPriceSeries] = {}

    def get(self, provider_id: str, symbol: str, schema_version: str) -> StockRecord | None:
        return self._records.get((provider_id, symbol.upper(), schema_version))

    def put(
        self,
        provider_id: str,
        symbol: str,
        schema_version: str,
        record: StockRecord,
    ) -> None:
        self._records[(provider_id, symbol.upper(), schema_version)] = record

    def status(self) -> CacheStatus:
        counts = {category: 0 for category in CacheCategory}
        for _, _, schema_version in self._records:
            counts[SqliteProviderCache._category_for_schema(schema_version)] += 1
        counts[CacheCategory.SECURITY_UNIVERSE] += len(self._universes)
        counts[CacheCategory.FINANCIAL_STATEMENTS] += len(self._statements)
        counts[CacheCategory.HISTORICAL_PRICES] += len(self._histories)
        categories = tuple(
            CacheCategoryStatus(
                category=category,
                ttl_seconds=int(DEFAULT_CACHE_TTLS[category].total_seconds()),
                entries=counts[category],
                expired_entries=0,
            )
            for category in CacheCategory
        )
        return CacheStatus(
            total_entries=sum(counts.values()),
            expired_entries=0,
            providers=tuple(
                sorted(
                    {
                        key[0]
                        for store in (
                            self._records,
                            self._universes,
                            self._statements,
                            self._histories,
                        )
                        for key in store
                    }
                )
            ),
            categories=categories,
        )

    def clear(self, category: CacheCategory | None = None) -> int:
        if category is None:
            count = (
                len(self._records)
                + len(self._universes)
                + len(self._statements)
                + len(self._histories)
            )
            self._records.clear()
            self._universes.clear()
            self._statements.clear()
            self._histories.clear()
            return count
        matching_records = tuple(
            key
            for key in self._records
            if SqliteProviderCache._category_for_schema(key[2]) is category
        )
        for key in matching_records:
            del self._records[key]
        count = len(matching_records)
        if category is CacheCategory.SECURITY_UNIVERSE:
            count += len(self._universes)
            self._universes.clear()
        elif category is CacheCategory.FINANCIAL_STATEMENTS:
            count += len(self._statements)
            self._statements.clear()
        elif category is CacheCategory.HISTORICAL_PRICES:
            count += len(self._histories)
            self._histories.clear()
        return count

    def get_universe(
        self, provider_id: str, universe_id: str, schema_version: str
    ) -> tuple[SecurityIdentity, ...] | None:
        return self._universes.get((provider_id, universe_id, schema_version))

    def put_universe(
        self,
        provider_id: str,
        universe_id: str,
        schema_version: str,
        securities: tuple[SecurityIdentity, ...],
    ) -> None:
        self._universes[(provider_id, universe_id, schema_version)] = securities

    def get_statements(
        self, provider_id: str, symbol: str, schema_version: str
    ) -> tuple[FinancialStatementSnapshot, ...] | None:
        return self._statements.get((provider_id, symbol.upper(), schema_version))

    def put_statements(
        self,
        provider_id: str,
        symbol: str,
        schema_version: str,
        statements: tuple[FinancialStatementSnapshot, ...],
    ) -> None:
        self._statements[(provider_id, symbol.upper(), schema_version)] = statements

    def get_history(
        self, provider_id: str, symbol: str, schema_version: str
    ) -> HistoricalPriceSeries | None:
        return self._histories.get((provider_id, symbol.upper(), schema_version))

    def put_history(
        self,
        provider_id: str,
        symbol: str,
        schema_version: str,
        history: HistoricalPriceSeries,
    ) -> None:
        self._histories[(provider_id, symbol.upper(), schema_version)] = history


class SqliteProviderCache:
    """Normalized provider cache with category TTLs and corruption recovery."""

    def __init__(
        self,
        path: Path,
        clock: Clock,
        *,
        ttls: Mapping[CacheCategory, timedelta] = DEFAULT_CACHE_TTLS,
    ) -> None:
        self._path = path
        self._clock = clock
        self._ttls = dict(ttls)
        if set(self._ttls) != set(CacheCategory) or any(
            value <= timedelta(0) for value in ttls.values()
        ):
            raise ValueError("cache TTLs must define every category with a positive duration")
        self._lock = RLock()
        self._recovered_corruption = False

    def get(self, provider_id: str, symbol: str, schema_version: str) -> StockRecord | None:
        category = self._category_for_schema(schema_version)
        with self._connection() as connection:
            row = connection.execute(
                "SELECT payload, expires_at FROM cache_entries WHERE "
                "provider_id = ? AND category = ? AND cache_key = ? AND schema_version = ?",
                (provider_id, category.value, f"record:{symbol.upper()}", schema_version),
            ).fetchone()
        if row is None or datetime.fromisoformat(row[1]) <= self._clock.now():
            return None
        try:
            return _load_model_json(row[0], StockRecord)
        except (ValidationError, ValueError, TypeError, DecimalException):
            return None

    def put(
        self,
        provider_id: str,
        symbol: str,
        schema_version: str,
        record: StockRecord,
    ) -> None:
        category = self._category_for_schema(schema_version)
        stored_at = self._clock.now()
        expires_at = stored_at + self._ttls[category]
        with self._connection() as connection:
            connection.execute(
                "INSERT INTO cache_entries(provider_id, category, cache_key, schema_version, "
                "payload, stored_at, expires_at) VALUES(?, ?, ?, ?, ?, ?, ?) "
                "ON CONFLICT(provider_id, category, cache_key, schema_version) DO UPDATE SET "
                "payload=excluded.payload, stored_at=excluded.stored_at, "
                "expires_at=excluded.expires_at",
                (
                    provider_id,
                    category.value,
                    f"record:{symbol.upper()}",
                    schema_version,
                    _model_json(record),
                    stored_at.isoformat(),
                    expires_at.isoformat(),
                ),
            )

    def status(self) -> CacheStatus:
        now = self._clock.now().isoformat()
        with self._connection() as connection:
            rows = connection.execute(
                "SELECT category, COUNT(*), "
                "SUM(CASE WHEN expires_at <= ? THEN 1 ELSE 0 END) "
                "FROM cache_entries GROUP BY category",
                (now,),
            ).fetchall()
            providers = tuple(
                row[0]
                for row in connection.execute(
                    "SELECT DISTINCT provider_id FROM cache_entries ORDER BY provider_id"
                ).fetchall()
            )
        by_category = {row[0]: (int(row[1]), int(row[2] or 0)) for row in rows}
        categories = tuple(
            CacheCategoryStatus(
                category=category,
                ttl_seconds=int(self._ttls[category].total_seconds()),
                entries=by_category.get(category.value, (0, 0))[0],
                expired_entries=by_category.get(category.value, (0, 0))[1],
            )
            for category in CacheCategory
        )
        return CacheStatus(
            total_entries=sum(item.entries for item in categories),
            expired_entries=sum(item.expired_entries for item in categories),
            providers=providers,
            categories=categories,
            recovered_corruption=self._recovered_corruption,
        )

    def clear(self, category: CacheCategory | None = None) -> int:
        with self._connection() as connection:
            if category is None:
                cursor = connection.execute("DELETE FROM cache_entries")
            else:
                cursor = connection.execute(
                    "DELETE FROM cache_entries WHERE category = ?", (category.value,)
                )
        return cursor.rowcount

    def get_universe(
        self, provider_id: str, universe_id: str, schema_version: str
    ) -> tuple[SecurityIdentity, ...] | None:
        payload = self._get_resource(
            provider_id,
            CacheCategory.SECURITY_UNIVERSE,
            f"universe:{universe_id}",
            schema_version,
            CachedUniverse,
        )
        return payload.securities if payload is not None else None

    def put_universe(
        self,
        provider_id: str,
        universe_id: str,
        schema_version: str,
        securities: tuple[SecurityIdentity, ...],
    ) -> None:
        self._put_resource(
            provider_id,
            CacheCategory.SECURITY_UNIVERSE,
            f"universe:{universe_id}",
            schema_version,
            CachedUniverse(securities=securities),
        )

    def get_statements(
        self, provider_id: str, symbol: str, schema_version: str
    ) -> tuple[FinancialStatementSnapshot, ...] | None:
        payload = self._get_resource(
            provider_id,
            CacheCategory.FINANCIAL_STATEMENTS,
            f"statements:{symbol.upper()}",
            schema_version,
            CachedStatements,
        )
        return payload.statements if payload is not None else None

    def put_statements(
        self,
        provider_id: str,
        symbol: str,
        schema_version: str,
        statements: tuple[FinancialStatementSnapshot, ...],
    ) -> None:
        self._put_resource(
            provider_id,
            CacheCategory.FINANCIAL_STATEMENTS,
            f"statements:{symbol.upper()}",
            schema_version,
            CachedStatements(statements=statements),
        )

    def get_history(
        self, provider_id: str, symbol: str, schema_version: str
    ) -> HistoricalPriceSeries | None:
        payload = self._get_resource(
            provider_id,
            CacheCategory.HISTORICAL_PRICES,
            f"history:{symbol.upper()}",
            schema_version,
            CachedHistory,
        )
        return payload.history if payload is not None else None

    def put_history(
        self,
        provider_id: str,
        symbol: str,
        schema_version: str,
        history: HistoricalPriceSeries,
    ) -> None:
        self._put_resource(
            provider_id,
            CacheCategory.HISTORICAL_PRICES,
            f"history:{symbol.upper()}",
            schema_version,
            CachedHistory(history=history),
        )

    def _get_resource[ModelT: BaseModel](
        self,
        provider_id: str,
        category: CacheCategory,
        cache_key: str,
        schema_version: str,
        model: type[ModelT],
    ) -> ModelT | None:
        with self._connection() as connection:
            row = connection.execute(
                "SELECT payload, expires_at FROM cache_entries WHERE "
                "provider_id = ? AND category = ? AND cache_key = ? AND schema_version = ?",
                (provider_id, category.value, cache_key, schema_version),
            ).fetchone()
        if row is None or datetime.fromisoformat(row[1]) <= self._clock.now():
            return None
        try:
            return _load_model_json(row[0], model)
        except (ValidationError, ValueError, TypeError, DecimalException):
            return None

    def _put_resource(
        self,
        provider_id: str,
        category: CacheCategory,
        cache_key: str,
        schema_version: str,
        payload: BaseModel,
    ) -> None:
        stored_at = self._clock.now()
        expires_at = stored_at + self._ttls[category]
        with self._connection() as connection:
            connection.execute(
                "INSERT INTO cache_entries(provider_id, category, cache_key, schema_version, "
                "payload, stored_at, expires_at) VALUES(?, ?, ?, ?, ?, ?, ?) "
                "ON CONFLICT(provider_id, category, cache_key, schema_version) DO UPDATE SET "
                "payload=excluded.payload, stored_at=excluded.stored_at, "
                "expires_at=excluded.expires_at",
                (
                    provider_id,
                    category.value,
                    cache_key,
                    schema_version,
                    _model_json(payload),
                    stored_at.isoformat(),
                    expires_at.isoformat(),
                ),
            )

    @contextmanager
    def _connection(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            try:
                connection = self._open()
            except (sqlite3.DatabaseError, OSError):
                self._backup_corrupt()
                try:
                    connection = self._open()
                except (sqlite3.DatabaseError, OSError) as error:
                    raise PersistenceError from error
                self._recovered_corruption = True
            try:
                yield connection
                connection.commit()
            except sqlite3.DatabaseError as error:
                connection.rollback()
                raise PersistenceError from error
            finally:
                connection.close()

    def _open(self) -> sqlite3.Connection:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        restrict_directory_to_owner(self._path.parent)
        connection = sqlite3.connect(self._path, timeout=5)
        restrict_file_to_owner(self._path)
        try:
            check = connection.execute("PRAGMA quick_check").fetchone()
            if check is None or check[0] != "ok":
                raise sqlite3.DatabaseError
            version = int(connection.execute("PRAGMA user_version").fetchone()[0])
            if version not in {0, CACHE_SCHEMA_VERSION}:
                raise sqlite3.DatabaseError
            connection.execute(
                "CREATE TABLE IF NOT EXISTS cache_entries("
                "provider_id TEXT NOT NULL, category TEXT NOT NULL, cache_key TEXT NOT NULL, "
                "schema_version TEXT NOT NULL, payload TEXT NOT NULL, stored_at TEXT NOT NULL, "
                "expires_at TEXT NOT NULL, "
                "PRIMARY KEY(provider_id, category, cache_key, schema_version))"
            )
            connection.execute(f"PRAGMA user_version = {CACHE_SCHEMA_VERSION}")
            connection.commit()
        except (sqlite3.DatabaseError, OSError):
            connection.close()
            raise
        return connection

    def _backup_corrupt(self) -> None:
        if not self._path.exists():
            return
        suffix = datetime.now(tz=UTC).strftime("%Y%m%dT%H%M%S%fZ")
        backup = self._path.with_name(f"{self._path.name}.corrupt-{suffix}")
        os.replace(self._path, backup)
        restrict_file_to_owner(backup)

    @staticmethod
    def _category_for_schema(schema_version: str) -> CacheCategory:
        if "history=True" in schema_version:
            return CacheCategory.HISTORICAL_PRICES
        if "statements=True" in schema_version:
            return CacheCategory.FINANCIAL_STATEMENTS
        metrics = schema_version.split(":", 2)[1] if ":" in schema_version else schema_version
        fundamental_markers = (
            "pe",
            "margin",
            "growth",
            "cash_flow",
            "debt",
            "ratio",
            "roe",
            "roa",
            "roic",
            "ebitda",
        )
        if any(marker in metrics for marker in fundamental_markers):
            return CacheCategory.RATIOS
        return CacheCategory.CURRENT_QUOTE


def _model_json(model: BaseModel) -> str:
    """Serialize an allow-listed model while retaining exact Decimal types."""

    return json.dumps(
        model.model_dump(mode="python"),
        default=_json_default,
        ensure_ascii=False,
        allow_nan=False,
        separators=(",", ":"),
    )


def _json_default(value: object) -> object:
    if isinstance(value, Decimal):
        return {"__stock_screener_decimal__": format(value, "f")}
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, UUID):
        return str(value)
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, (set, frozenset)):
        return sorted(value)
    raise TypeError("unsupported persistence value")


def _load_model_json[ModelT: BaseModel](payload: str, model: type[ModelT]) -> ModelT:
    data = json.loads(payload, object_hook=_json_object_hook)
    return model.model_validate(data)


def _json_object_hook(value: dict[str, Any]) -> object:
    if set(value) == {"__stock_screener_decimal__"}:
        raw = value["__stock_screener_decimal__"]
        if not isinstance(raw, str):
            raise ValueError("invalid persisted decimal")
        return Decimal(raw)
    return value
