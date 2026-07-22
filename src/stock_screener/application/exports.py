"""Atomic, allow-listed CSV and JSON result export service."""

from __future__ import annotations

import csv
import io
import json
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

from stock_screener.application.ports import ExportWriter
from stock_screener.domain.errors import ExportWriteError, ResultsNotAvailableError
from stock_screener.domain.observations import MetricObservation
from stock_screener.domain.screening import ScreeningMatch, ScreeningResult
from stock_screener.screening.metrics import (
    IDENTITY_METRICS,
    identity_value,
    observation_for,
    observations_for,
)
from stock_screener.utilities.clock import Clock
from stock_screener.utilities.names import validate_safe_name

EXPORT_SCHEMA_VERSION = 1
MONETARY_METRICS = frozenset(
    {
        "price",
        "market_cap",
        "dollar_volume",
        "free_cash_flow",
        "sma20",
        "sma50",
        "sma200",
        "atr14",
    }
)


@dataclass(frozen=True, slots=True)
class ExportReceipt:
    """Safe summary of one completed export."""

    format: str
    path: Path
    rows: int
    schema_version: int = EXPORT_SCHEMA_VERSION


class ExportService:
    """Write result snapshots only to the fixed per-user export directory."""

    def __init__(
        self,
        writer: ExportWriter,
        clock: Clock,
        application_version: str,
    ) -> None:
        self._writer = writer
        self._clock = clock
        self._application_version = application_version

    def save(
        self,
        result: ScreeningResult | None,
        format_name: str,
        safe_name: str | None,
        *,
        columns: tuple[str, ...] | None = None,
    ) -> ExportReceipt:
        normalized_format = self.validate_request(format_name, safe_name)
        if result is None:
            raise ResultsNotAvailableError
        stem = self._safe_stem(safe_name, normalized_format, result)
        filename = f"{stem}.{normalized_format}"
        if self._writer.exists(filename):
            raise ExportWriteError
        payload = (
            self._csv_bytes(result, columns)
            if normalized_format == "csv"
            else self._json_bytes(result, columns)
        )
        path = self._writer.write_atomic(filename, payload)
        return ExportReceipt(normalized_format, path, len(result.matches))

    def validate_request(self, format_name: str, safe_name: str | None) -> str:
        """Validate user-controlled export tokens before result-state lookup."""

        normalized_format = format_name.casefold()
        if normalized_format not in {"csv", "json"}:
            raise ExportWriteError
        if safe_name is not None:
            self._safe_stem(safe_name, normalized_format, None)
        return normalized_format

    @staticmethod
    def _safe_stem(
        safe_name: str | None,
        format_name: str,
        result: ScreeningResult | None,
    ) -> str:
        if safe_name is None:
            if result is None:
                raise ResultsNotAvailableError
            return f"screening-{str(result.run_id)[:8]}"
        name = safe_name.strip()
        suffix = f".{format_name}"
        if name.casefold().endswith(suffix):
            name = name[: -len(suffix)]
        return validate_safe_name(name, kind="export")

    def _csv_bytes(self, result: ScreeningResult, columns: tuple[str, ...] | None) -> bytes:
        selected = self._selected_metrics(result, columns)
        header = [
            "schema_version",
            "run_id",
            "rank",
            "strategy_id",
            "strategy_version",
            "score",
            "score_coverage",
            "instrument_id",
            "symbol",
            "exchange_mic",
            "name",
            "currency",
            "data_as_of",
            "run_status",
            "match_reason_codes",
            "risk_warning_codes",
        ]
        for metric in selected:
            header.extend(
                (
                    metric,
                    f"{metric}__source_provider",
                    f"{metric}__as_of",
                    f"{metric}__status",
                )
            )
            if metric in MONETARY_METRICS:
                header.append(f"{metric}__currency")
        output = io.StringIO(newline="")
        writer = csv.writer(output, lineterminator="\r\n")
        writer.writerow(header)
        for match in result.matches:
            row = self._csv_core(result, match)
            for metric in selected:
                identity = identity_value(match.stock, metric)
                if metric in IDENTITY_METRICS:
                    row.extend(
                        (
                            self._formula_safe(identity) if identity is not None else "",
                            (result.request.provider_id or "") if identity is not None else "",
                            "",
                            "AVAILABLE" if identity is not None else "MISSING",
                        )
                    )
                    continue
                observation = observation_for(match.stock, metric)
                if observation is None:
                    row.extend(("", "", "", "MISSING"))
                    if metric in MONETARY_METRICS:
                        row.append("")
                else:
                    row.extend(
                        (
                            self._csv_value(observation),
                            self._formula_safe(observation.source_provider),
                            self._timestamp(observation.as_of) or "",
                            observation.freshness_status.value,
                        )
                    )
                    if metric in MONETARY_METRICS:
                        row.append(observation.currency or "")
            writer.writerow(row)
        return output.getvalue().encode("utf-8-sig")

    def _csv_core(self, result: ScreeningResult, match: ScreeningMatch) -> list[str]:
        currency = next(
            (item.currency for item in observations_for(match.stock) if item.currency is not None),
            None,
        )
        return [
            str(EXPORT_SCHEMA_VERSION),
            str(result.run_id),
            str(match.rank),
            result.request.strategy_id,
            result.request.strategy_version,
            self._decimal(match.score),
            self._decimal(match.score_coverage),
            self._formula_safe(match.stock.identity.instrument_id),
            self._formula_safe(match.stock.identity.symbol),
            self._formula_safe(match.stock.identity.exchange),
            self._formula_safe(match.stock.identity.name or ""),
            currency or "",
            self._timestamp(self._match_as_of(match)) or "",
            result.status.value,
            "|".join(item.code for item in match.top_reasons),
            "|".join(item.code for item in match.risk_warnings),
        ]

    def _json_bytes(self, result: ScreeningResult, columns: tuple[str, ...] | None) -> bytes:
        document = {
            "schema_version": EXPORT_SCHEMA_VERSION,
            "exported_at": self._timestamp(self._clock.now()),
            "application_version": self._application_version,
            "run": self._result_json(result, columns),
            "results": [self._match_json(item) for item in result.matches],
            "candidate_audits": [
                {
                    "instrument_id": item.identity.instrument_id,
                    "symbol": item.identity.symbol,
                    "disposition": item.disposition.value,
                    "filter_evaluations": [
                        {
                            "filter_id": evaluation.filter_id,
                            "metric_name": evaluation.metric_name,
                            "outcome": evaluation.outcome.value,
                            "freshness_status": (
                                evaluation.freshness_status.value
                                if evaluation.freshness_status is not None
                                else None
                            ),
                            "missing_reason": (
                                evaluation.missing_reason.value
                                if evaluation.missing_reason is not None
                                else None
                            ),
                            "used_stale_value": evaluation.used_stale_value,
                        }
                        for evaluation in item.evaluations
                    ],
                }
                for item in result.candidate_audits
            ],
        }
        try:
            text = json.dumps(
                document,
                ensure_ascii=False,
                allow_nan=False,
                indent=2,
                sort_keys=True,
            )
        except (TypeError, ValueError) as error:
            raise ExportWriteError from error
        return (text + "\n").encode("utf-8")

    def _result_json(
        self, result: ScreeningResult, columns: tuple[str, ...] | None
    ) -> dict[str, Any]:
        request = result.request
        return {
            "run_id": str(result.run_id),
            "status": result.status.value,
            "requested_at": self._timestamp(request.requested_at),
            "completed_at": self._timestamp(result.completed_at),
            "provider_id": request.provider_id,
            "capability_version": request.capability_version,
            "universe_id": request.universe_id,
            "strategy_id": request.strategy_id,
            "strategy_version": request.strategy_version,
            "score_name": request.score_name,
            "score_version": request.score_version,
            "indicator_version": request.indicator_version,
            "risk_warning_version": request.risk_warning_version,
            "missing_data_policy": request.missing_data_policy.value,
            "allow_stale": request.allow_stale,
            "refresh": request.refresh,
            "filter_expression": {
                "logic": request.filter_logic.value,
                "conditions": [
                    {
                        "id": item.id,
                        "metric_name": item.metric_name,
                        "operator": item.operator.value,
                        "operands": [self._json_value(value) for value in item.operands],
                        "data_type": item.data_type.value,
                        "unit": item.unit.value,
                        "null_handling": item.null_handling.value,
                        "enabled": item.enabled,
                        "validation_warnings": list(item.validation_warnings),
                    }
                    for item in request.filters
                ],
            },
            "sort": [
                {"field": item.field, "direction": item.direction.value} for item in request.sort
            ],
            "columns": list(columns or request.columns),
            "counts": {
                "universe": result.counts.universe,
                "evaluated": result.counts.evaluated,
                "matched": result.counts.matched,
                "returned": result.counts.returned,
                "failed_filter": result.counts.failed_filter,
                "excluded_missing": result.counts.excluded_missing,
                "shown_missing": result.counts.shown_missing,
                "failed_data": result.counts.failed_data,
            },
            "data_watermark": self._timestamp(
                max(
                    (
                        timestamp.as_of
                        for match in result.matches
                        for timestamp in match.source_timestamps
                        if timestamp.as_of is not None
                    ),
                    default=None,
                )
            ),
            "diagnostics": list(result.diagnostics),
        }

    def _match_json(self, match: ScreeningMatch) -> dict[str, Any]:
        identity = match.stock.identity
        return {
            "rank": match.rank,
            "identity": {
                "instrument_id": identity.instrument_id,
                "symbol": identity.symbol,
                "exchange": identity.exchange,
                "name": identity.name,
                "sector": identity.sector,
                "industry": identity.industry,
                "security_type": identity.security_type.value,
                "country": identity.country,
            },
            "score_name": match.score_name,
            "score_version": match.score_version,
            "score": self._json_value(match.score),
            "score_coverage": self._json_value(match.score_coverage),
            "observations": {
                item.metric_name: self._observation_json(item)
                for item in observations_for(match.stock)
            },
            "matched_filter_ids": list(match.matched_filter_ids),
            "top_reasons": [
                {
                    "code": item.code,
                    "message": item.message,
                    "metric_names": list(item.metric_names),
                }
                for item in match.top_reasons
            ],
            "score_components": [
                {
                    "factor_code": item.factor_code,
                    "metric_names": list(item.metric_names),
                    "weight": self._json_value(item.weight),
                    "normalized_value": self._json_value(item.normalized_value),
                    "weighted_points": self._json_value(item.weighted_points),
                    "available": item.available,
                    "explanation": item.explanation,
                }
                for item in match.score_contributions
            ],
            "missing_metrics": list(match.missing_metric_names),
            "stale_metrics": list(match.stale_metric_names),
            "risk_warnings": [
                {
                    "code": item.code,
                    "rule_version": item.rule_version,
                    "severity": item.severity.value,
                    "message": item.message,
                    "metric_names": list(item.metric_names),
                }
                for item in match.risk_warnings
            ],
        }

    def _observation_json(self, item: MetricObservation) -> dict[str, Any]:
        return {
            "value": self._json_value(item.value),
            "source_provider": item.source_provider,
            "as_of": self._timestamp(item.as_of),
            "observed_at": self._timestamp(item.observed_at),
            "freshness_status": item.freshness_status.value,
            "missing_reason": item.missing_reason.value
            if item.missing_reason is not None
            else None,
            "currency": item.currency,
            "source_currency_text": item.source_currency_text,
            "financial_period": (
                {
                    "kind": item.financial_period.kind.value,
                    "fiscal_year": item.financial_period.fiscal_year,
                    "period_end": (
                        item.financial_period.period_end.isoformat()
                        if item.financial_period.period_end is not None
                        else None
                    ),
                    "filing_date": (
                        item.financial_period.filing_date.isoformat()
                        if item.financial_period.filing_date is not None
                        else None
                    ),
                    "accepted_at": self._timestamp(item.financial_period.accepted_at),
                    "source_timestamp_text": item.financial_period.source_timestamp_text,
                    "reported_currency": item.financial_period.reported_currency,
                    "source_currency_text": item.financial_period.source_currency_text,
                }
                if item.financial_period is not None
                else None
            ),
            "derivation_version": item.derivation_version,
        }

    @staticmethod
    def _selected_metrics(
        result: ScreeningResult, columns: tuple[str, ...] | None
    ) -> tuple[str, ...]:
        return tuple(
            item
            for item in (columns or result.request.columns)
            if item not in {"rank", "symbol", "score", "score_coverage", "warnings"}
        )

    @staticmethod
    def _match_as_of(match: ScreeningMatch) -> datetime | None:
        return max(
            (item.as_of for item in match.source_timestamps if item.as_of is not None),
            default=None,
        )

    @classmethod
    def _csv_value(cls, observation: MetricObservation) -> str:
        value = observation.value
        if value is None:
            return ""
        if isinstance(value, Decimal):
            return format(value, "f")
        if isinstance(value, bool):
            return str(value).lower()
        if isinstance(value, str):
            return cls._formula_safe(value)
        return str(value)

    @staticmethod
    def _decimal(value: Decimal | None) -> str:
        return format(value, "f") if value is not None else ""

    @staticmethod
    def _json_value(value: Decimal | int | str | bool | None) -> str | int | bool | None:
        return format(value, "f") if isinstance(value, Decimal) else value

    @staticmethod
    def _timestamp(value: datetime | None) -> str | None:
        if value is None:
            return None
        return value.astimezone(UTC).isoformat().replace("+00:00", "Z")

    @staticmethod
    def _formula_safe(value: str) -> str:
        inspected = value.lstrip(" \t\r\n")
        return f"'{value}" if inspected.startswith(("=", "+", "-", "@")) else value
