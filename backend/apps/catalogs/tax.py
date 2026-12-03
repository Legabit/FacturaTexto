"""Authoritative server-side CFDI 4.0 tax calculation engine (IVA, RESICO ISR, IEPS)."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from enum import StrEnum
from typing import Any

_CENT = Decimal("0.01")
_RESICO_ISR_RATE = Decimal("0.0125")
_MAX_PERCENT_IEPS = Decimal("2.00")
_MAX_FIXED_IEPS = Decimal("1000000.00")
_ALLOWED_CONFIG_KEYS = frozenset(
    {"iva_mode", "apply_resico_isr_retention", "ieps_type", "ieps_rate"}
)


class TaxConfigurationError(ValueError):
    """Raised when tax configuration or line inputs are invalid."""


class IvaMode(StrEnum):
    STANDARD_16 = "STANDARD_16"
    BORDER_8 = "BORDER_8"
    ZERO = "ZERO"
    EXEMPT = "EXEMPT"


class IepsType(StrEnum):
    NONE = "NONE"
    PERCENT = "PERCENT"
    FIXED = "FIXED"


_IVA_RATES: dict[IvaMode, Decimal] = {
    IvaMode.STANDARD_16: Decimal("0.16"),
    IvaMode.BORDER_8: Decimal("0.08"),
    IvaMode.ZERO: Decimal("0.00"),
    IvaMode.EXEMPT: Decimal("0.00"),
}


@dataclass(frozen=True)
class TaxConfig:
    iva_mode: IvaMode = IvaMode.STANDARD_16
    apply_resico_isr_retention: bool = False
    ieps_type: IepsType = IepsType.NONE
    ieps_rate: Decimal = Decimal("0.00")


@dataclass(frozen=True)
class LineItemTaxResult:
    subtotal: Decimal
    ieps_amount: Decimal
    iva_amount: Decimal
    isr_retention_amount: Decimal
    total: Decimal


@dataclass(frozen=True)
class InvoiceTaxSummary:
    subtotal: Decimal
    ieps_amount: Decimal
    iva_amount: Decimal
    isr_retention_amount: Decimal
    total: Decimal


def _to_decimal(value: Any, *, field_name: str) -> Decimal:
    if isinstance(value, bool):
        raise TaxConfigurationError(f"{field_name} cannot be a boolean.")
    try:
        dec = Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise TaxConfigurationError(f"{field_name} must be a valid decimal.") from exc
    if not dec.is_finite():
        raise TaxConfigurationError(f"{field_name} must be finite.")
    return dec


def _quantize(amount: Decimal) -> Decimal:
    return amount.quantize(_CENT, rounding=ROUND_HALF_UP)


def validate_tax_config(raw: Any) -> TaxConfig:
    """Validate and parse an ItemTemplate tax_config JSON object."""
    if not isinstance(raw, dict):
        raise TaxConfigurationError("tax_config must be an object.")

    unknown_keys = set(raw.keys()) - _ALLOWED_CONFIG_KEYS
    if unknown_keys:
        raise TaxConfigurationError(
            f"Unsupported tax_config fields: {', '.join(sorted(unknown_keys))}"
        )

    raw_iva = raw.get("iva_mode", IvaMode.STANDARD_16.value)
    try:
        iva_mode = IvaMode(str(raw_iva))
    except ValueError as exc:
        raise TaxConfigurationError(f"Unsupported iva_mode: {raw_iva!r}") from exc

    raw_resico = raw.get("apply_resico_isr_retention", False)
    if not isinstance(raw_resico, bool):
        raise TaxConfigurationError("apply_resico_isr_retention must be a boolean.")

    raw_ieps_type = raw.get("ieps_type", IepsType.NONE.value)
    try:
        ieps_type = IepsType(str(raw_ieps_type))
    except ValueError as exc:
        raise TaxConfigurationError(f"Unsupported ieps_type: {raw_ieps_type!r}") from exc

    raw_ieps_rate = raw.get("ieps_rate", "0.00")
    ieps_rate = _to_decimal(raw_ieps_rate, field_name="ieps_rate")

    if ieps_type == IepsType.NONE:
        if ieps_rate != Decimal("0"):
            raise TaxConfigurationError("ieps_rate must be 0 when ieps_type is NONE.")
        ieps_rate = Decimal("0.00")
    elif ieps_type == IepsType.PERCENT:
        if ieps_rate <= Decimal("0") or ieps_rate > _MAX_PERCENT_IEPS:
            raise TaxConfigurationError("Percent ieps_rate must be > 0 and <= 2.00.")
    elif ieps_rate <= Decimal("0") or ieps_rate > _MAX_FIXED_IEPS:
        raise TaxConfigurationError("Fixed ieps_rate must be > 0 and <= 1000000.00.")

    return TaxConfig(
        iva_mode=iva_mode,
        apply_resico_isr_retention=raw_resico,
        ieps_type=ieps_type,
        ieps_rate=ieps_rate,
    )


class TaxCalculatorService:
    """Deterministic CFDI 4.0 line-item and invoice tax calculator."""

    @staticmethod
    def calculate_line(
        *,
        quantity: Decimal,
        unit_price: Decimal,
        config: TaxConfig,
    ) -> LineItemTaxResult:
        qty = _to_decimal(quantity, field_name="quantity")
        price = _to_decimal(unit_price, field_name="unit_price")

        if qty <= Decimal("0"):
            raise TaxConfigurationError("quantity must be greater than zero.")
        if price < Decimal("0"):
            raise TaxConfigurationError("unit_price cannot be negative.")

        subtotal = _quantize(qty * price)

        if config.ieps_type == IepsType.PERCENT:
            ieps_amount = _quantize(subtotal * config.ieps_rate)
        elif config.ieps_type == IepsType.FIXED:
            ieps_amount = _quantize(qty * config.ieps_rate)
        else:
            ieps_amount = Decimal("0.00")

        # Under Mexican LIVA, IEPS forms part of the IVA taxable base.
        iva_base = subtotal + ieps_amount
        iva_amount = _quantize(iva_base * _IVA_RATES[config.iva_mode])

        isr_retention_amount = (
            _quantize(subtotal * _RESICO_ISR_RATE)
            if config.apply_resico_isr_retention
            else Decimal("0.00")
        )

        total = _quantize(subtotal + ieps_amount + iva_amount - isr_retention_amount)
        return LineItemTaxResult(
            subtotal=subtotal,
            ieps_amount=ieps_amount,
            iva_amount=iva_amount,
            isr_retention_amount=isr_retention_amount,
            total=total,
        )

    @staticmethod
    def summarize_invoice(lines: Sequence[LineItemTaxResult]) -> InvoiceTaxSummary:
        subtotal = Decimal("0.00")
        ieps_amount = Decimal("0.00")
        iva_amount = Decimal("0.00")
        isr_retention_amount = Decimal("0.00")
        total = Decimal("0.00")
        for line in lines:
            subtotal += line.subtotal
            ieps_amount += line.ieps_amount
            iva_amount += line.iva_amount
            isr_retention_amount += line.isr_retention_amount
            total += line.total
        return InvoiceTaxSummary(
            subtotal=_quantize(subtotal),
            ieps_amount=_quantize(ieps_amount),
            iva_amount=_quantize(iva_amount),
            isr_retention_amount=_quantize(isr_retention_amount),
            total=_quantize(total),
        )
