"""Mexican SAT fiscal format validators (RFC, postal code, regimes, CFDI codes)."""

from __future__ import annotations

import re

from django.core.exceptions import ValidationError

# Persona Moral (12 chars) or Persona Fisica (13 chars) Mexican RFC
_RFC_RE = re.compile(r"^[A-ZÑ&]{3,4}[0-9]{6}[A-Z0-9]{3}$")
_POSTAL_CODE_RE = re.compile(r"^[0-9]{5}$")
_SAT_PRODUCT_KEY_RE = re.compile(r"^[0-9]{8}$")
_SAT_UNIT_KEY_RE = re.compile(r"^[A-Z0-9]{2,3}$")

SAT_TAX_REGIMES: frozenset[str] = frozenset(
    {
        "601",  # General de Ley Personas Morales
        "603",  # Personas Morales con Fines no Lucrativos
        "605",  # Sueldos y Salarios
        "606",  # Arrendamiento
        "607",  # Regimen de Enajenacion o Adquisicion de Bienes
        "608",  # Demas ingresos
        "610",  # Residentes en el Extranjero
        "611",  # Ingresos por Dividendos
        "612",  # Personas Fisicas con Actividades Empresariales y Profesionales
        "614",  # Ingresos por intereses
        "615",  # Regimen de los ingresos por obtencion de premios
        "616",  # Sin obligaciones fiscales
        "620",  # Sociedades Cooperativas de Produccion
        "621",  # Incorporacion Fiscal
        "622",  # Actividades Agricolas, Ganaderas, Silvicolas y Pesqueras
        "623",  # Opcional para Grupos de Sociedades
        "624",  # Coordinados
        "625",  # Plataformas Tecnologicas
        "626",  # Regimen Simplificado de Confianza (RESICO)
    }
)

SAT_PAYMENT_FORMS: frozenset[str] = frozenset(
    {
        "01",  # Efectivo
        "02",  # Cheque nominativo
        "03",  # Transferencia electronica de fondos
        "04",  # Tarjeta de credito
        "05",  # Monedero electronico
        "06",  # Dinero electronico
        "08",  # Vales de despensa
        "12",  # Dacion en pago
        "13",  # Pago por subrogacion
        "14",  # Pago por consignacion
        "15",  # Condonacion
        "17",  # Compensacion
        "23",  # Novacion
        "24",  # Confusion
        "25",  # Remision de deuda
        "26",  # Prescripcion o caducidad
        "27",  # A satisfaccion del acreedor
        "28",  # Tarjeta de debito
        "29",  # Tarjeta de servicios
        "30",  # Aplicacion de anticipos
        "31",  # Intermediario pagos
        "99",  # Por definir
    }
)

SAT_CFDI_USES: frozenset[str] = frozenset(
    {
        "G01",
        "G02",
        "G03",
        "I01",
        "I02",
        "I03",
        "I04",
        "I05",
        "I06",
        "I07",
        "I08",
        "D01",
        "D02",
        "D03",
        "D04",
        "D05",
        "D06",
        "D07",
        "D08",
        "D09",
        "D10",
        "S01",
        "CP01",
        "CN01",
    }
)


def normalize_rfc(value: str) -> str:
    """Uppercase and strip a Mexican RFC string."""
    return value.strip().upper()


def validate_rfc(value: str) -> None:
    """Validate Mexican RFC format (12 or 13 characters)."""
    normalized = normalize_rfc(value)
    if not _RFC_RE.match(normalized):
        raise ValidationError("Invalid Mexican RFC format.", code="invalid_rfc")


def validate_postal_code(value: str) -> None:
    """Validate 5-digit Mexican fiscal postal code."""
    if not _POSTAL_CODE_RE.match(value.strip()):
        raise ValidationError("Postal code must be 5 digits.", code="invalid_postal_code")


def validate_sat_tax_regime(value: str) -> None:
    """Validate SAT CFDI 4.0 tax regime code (including RESICO 626)."""
    if value.strip() not in SAT_TAX_REGIMES:
        raise ValidationError("Unsupported SAT tax regime code.", code="invalid_tax_regime")


def validate_sat_product_key(value: str) -> None:
    """Validate 8-digit SAT ClaveProdServ."""
    if not _SAT_PRODUCT_KEY_RE.match(value.strip()):
        raise ValidationError(
            "SAT ClaveProdServ must be an 8-digit numeric code.",
            code="invalid_sat_product_key",
        )


def validate_sat_unit_key(value: str) -> None:
    """Validate SAT ClaveUnidad (2-3 uppercase alphanumeric chars)."""
    if not _SAT_UNIT_KEY_RE.match(value.strip().upper()):
        raise ValidationError(
            "SAT ClaveUnidad must be 2 to 3 uppercase alphanumeric characters.",
            code="invalid_sat_unit_key",
        )


def validate_sat_payment_form(value: str) -> None:
    """Validate SAT FormaPago code."""
    if value.strip() not in SAT_PAYMENT_FORMS:
        raise ValidationError("Unsupported SAT payment form code.", code="invalid_payment_form")


def validate_sat_cfdi_use(value: str) -> None:
    """Validate SAT UsoCFDI code."""
    if value.strip().upper() not in SAT_CFDI_USES:
        raise ValidationError("Unsupported SAT CFDI use code.", code="invalid_cfdi_use")
