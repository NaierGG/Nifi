"""Canonical typed filter conditions and AND-only expression metadata."""

from __future__ import annotations

from decimal import Decimal
from enum import StrEnum
from typing import Self

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from stock_screener.domain.observations import MetricValue


class FilterOperator(StrEnum):
    """MVP comparison operators."""

    LESS_THAN = "<"
    LESS_THAN_OR_EQUAL = "<="
    GREATER_THAN = ">"
    GREATER_THAN_OR_EQUAL = ">="
    EQUAL = "="
    NOT_EQUAL = "!="
    BETWEEN = "between"


class FilterLogic(StrEnum):
    """MVP expression logic; future nodes may add OR and NOT."""

    AND = "AND"


class MetricDataType(StrEnum):
    """Canonical filter value types."""

    TEXT = "text"
    DECIMAL = "decimal"
    INTEGER = "integer"
    BOOLEAN = "boolean"


class MetricUnit(StrEnum):
    """Canonical internal units used by the filter language."""

    NONE = "none"
    CURRENCY = "currency"
    CURRENCY_PER_SHARE = "currency_per_share"
    SHARES = "shares"
    MULTIPLE = "multiple"
    RATIO = "ratio"
    INDEX = "index"
    BOOLEAN = "boolean"


class NullHandling(StrEnum):
    """How an enabled condition treats unavailable observations."""

    EXCLUDE = "exclude"


class FilterCondition(BaseModel):
    """One validated, normalized filter predicate."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    id: str = Field(pattern=r"^F[1-9][0-9]*$")
    metric_name: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    operator: FilterOperator
    operands: tuple[MetricValue, ...]
    data_type: MetricDataType
    unit: MetricUnit
    null_handling: NullHandling = NullHandling.EXCLUDE
    enabled: bool = True
    validation_warnings: tuple[str, ...] = ()

    @field_validator("id", mode="before")
    @classmethod
    def normalize_id(cls, value: object) -> object:
        return value.strip().upper() if isinstance(value, str) else value

    @field_validator("operands", mode="before")
    @classmethod
    def reject_nonfinite_operands(cls, value: object) -> object:
        if isinstance(value, (tuple, list)):
            for operand in value:
                if isinstance(operand, float):
                    raise ValueError("floating-point operands are not accepted")
                if isinstance(operand, Decimal) and not operand.is_finite():
                    raise ValueError("filter operands must be finite")
        return value

    @model_validator(mode="after")
    def validate_operand_count_and_types(self) -> Self:
        expected = 2 if self.operator is FilterOperator.BETWEEN else 1
        if len(self.operands) != expected:
            raise ValueError(f"{self.operator.value} requires exactly {expected} operand(s)")
        if self.operator is FilterOperator.BETWEEN:
            lower, upper = self.operands
            if isinstance(lower, (str, bool)) or isinstance(upper, (str, bool)):
                raise ValueError("between requires numeric operands")
            if Decimal(lower) >= Decimal(upper):
                raise ValueError("between operands must be in ascending order")
        return self
