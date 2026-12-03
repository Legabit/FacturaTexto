"""Deterministic and Hypothesis fuzz tests for CFDI 4.0 TaxCalculatorService."""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from apps.catalogs.tax import (
    IepsType,
    IvaMode,
    TaxCalculatorService,
    TaxConfig,
    TaxConfigurationError,
    validate_tax_config,
)


def test_tax_calculator_iva_resico_and_ieps_examples() -> None:
    # Standard 16% IVA + RESICO 1.25% ISR retention
    resico_cfg = validate_tax_config(
        {"iva_mode": "STANDARD_16", "apply_resico_isr_retention": True}
    )
    res1 = TaxCalculatorService.calculate_line(
        quantity=Decimal("2"),
        unit_price=Decimal("500.00"),
        config=resico_cfg,
    )
    assert res1.subtotal == Decimal("1000.00")
    assert res1.ieps_amount == Decimal("0.00")
    assert res1.iva_amount == Decimal("160.00")
    assert res1.isr_retention_amount == Decimal("12.50")
    assert res1.total == Decimal("1147.50")

    # Percent IEPS + Border 8% IVA (IVA applies over subtotal + IEPS)
    ieps_pct_cfg = validate_tax_config(
        {
            "iva_mode": "BORDER_8",
            "apply_resico_isr_retention": False,
            "ieps_type": "PERCENT",
            "ieps_rate": "0.08",
        }
    )
    res2 = TaxCalculatorService.calculate_line(
        quantity=Decimal("1"),
        unit_price=Decimal("100.00"),
        config=ieps_pct_cfg,
    )
    assert res2.subtotal == Decimal("100.00")
    assert res2.ieps_amount == Decimal("8.00")
    assert res2.iva_amount == Decimal("8.64")
    assert res2.total == Decimal("116.64")

    # Fixed IEPS per unit + Zero IVA
    ieps_fixed_cfg = validate_tax_config(
        {
            "iva_mode": "ZERO",
            "apply_resico_isr_retention": False,
            "ieps_type": "FIXED",
            "ieps_rate": "1.50",
        }
    )
    res3 = TaxCalculatorService.calculate_line(
        quantity=Decimal("3"),
        unit_price=Decimal("20.00"),
        config=ieps_fixed_cfg,
    )
    assert res3.subtotal == Decimal("60.00")
    assert res3.ieps_amount == Decimal("4.50")
    assert res3.iva_amount == Decimal("0.00")
    assert res3.total == Decimal("64.50")

    summary = TaxCalculatorService.summarize_invoice([res1, res2, res3])
    assert summary.subtotal == Decimal("1160.00")
    assert summary.ieps_amount == Decimal("12.50")
    assert summary.iva_amount == Decimal("168.64")
    assert summary.isr_retention_amount == Decimal("12.50")
    assert summary.total == Decimal("1328.64")


@pytest.mark.parametrize(
    "bad_cfg",
    [
        "not-a-dict",
        {"unknown_key": True},
        {"iva_mode": "INVALID"},
        {"apply_resico_isr_retention": "yes"},
        {"ieps_type": "INVALID"},
        {"ieps_type": "NONE", "ieps_rate": "0.10"},
        {"ieps_type": "PERCENT", "ieps_rate": "0"},
        {"ieps_type": "PERCENT", "ieps_rate": "2.50"},
        {"ieps_type": "FIXED", "ieps_rate": "-1"},
        {"ieps_type": "FIXED", "ieps_rate": True},
        {"ieps_type": "PERCENT", "ieps_rate": "NaN"},
    ],
)
def test_validate_tax_config_rejects_invalid_inputs(bad_cfg: object) -> None:
    with pytest.raises(TaxConfigurationError):
        validate_tax_config(bad_cfg)


def test_calculate_line_rejects_bad_quantity_or_price() -> None:
    cfg = TaxConfig()
    with pytest.raises(TaxConfigurationError):
        TaxCalculatorService.calculate_line(
            quantity="not-a-decimal",  # type: ignore[arg-type]
            unit_price=Decimal("10"),
            config=cfg,
        )
    with pytest.raises(TaxConfigurationError):
        TaxCalculatorService.calculate_line(
            quantity=True,  # type: ignore[arg-type]
            unit_price=Decimal("10"),
            config=cfg,
        )
    with pytest.raises(TaxConfigurationError):
        TaxCalculatorService.calculate_line(
            quantity=Decimal("0"), unit_price=Decimal("10"), config=cfg
        )
    with pytest.raises(TaxConfigurationError):
        TaxCalculatorService.calculate_line(
            quantity=Decimal("1"), unit_price=Decimal("-1"), config=cfg
        )
    with pytest.raises(TaxConfigurationError):
        TaxCalculatorService.calculate_line(
            quantity=Decimal("NaN"), unit_price=Decimal("10"), config=cfg
        )


@given(
    quantity=st.decimals(min_value=Decimal("0.0001"), max_value=Decimal("10000"), places=4),
    unit_price=st.decimals(min_value=Decimal("0.0000"), max_value=Decimal("100000"), places=4),
    iva_mode=st.sampled_from(list(IvaMode)),
    apply_resico=st.booleans(),
    ieps_type=st.sampled_from(list(IepsType)),
    ieps_rate=st.decimals(min_value=Decimal("0.01"), max_value=Decimal("1.50"), places=4),
)
@settings(max_examples=1000)
def test_hypothesis_tax_math_exact_invariants(
    quantity: Decimal,
    unit_price: Decimal,
    iva_mode: IvaMode,
    apply_resico: bool,
    ieps_type: IepsType,
    ieps_rate: Decimal,
) -> None:
    cfg = TaxConfig(
        iva_mode=iva_mode,
        apply_resico_isr_retention=apply_resico,
        ieps_type=ieps_type,
        ieps_rate=Decimal("0.00") if ieps_type == IepsType.NONE else ieps_rate,
    )
    res = TaxCalculatorService.calculate_line(
        quantity=quantity,
        unit_price=unit_price,
        config=cfg,
    )
    cent = Decimal("0.01")
    for val in (
        res.subtotal,
        res.ieps_amount,
        res.iva_amount,
        res.isr_retention_amount,
        res.total,
    ):
        assert val.is_finite()
        assert val == val.quantize(cent, rounding=ROUND_HALF_UP)
        assert val >= Decimal("0.00")

    assert res.total == (
        res.subtotal + res.ieps_amount + res.iva_amount - res.isr_retention_amount
    ).quantize(cent, rounding=ROUND_HALF_UP)
