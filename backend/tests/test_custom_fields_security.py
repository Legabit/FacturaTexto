"""Security, IDOR, ReDoS, and Hypothesis fuzz tests for CustomFieldEngine & Custom Catalogs."""

from __future__ import annotations

import pytest
from django.db import IntegrityError, transaction
from hypothesis import given, settings
from hypothesis import strategies as st
from rest_framework.test import APIClient

from apps.accounts.models import Membership, PortalRole, WhatsAppRole
from apps.catalogs.custom_fields import (
    CustomFieldEngine,
    CustomFieldValidationError,
    format_target_value,
)
from apps.catalogs.models import (
    Customer,
    FieldSourceType,
    FieldTargetMapping,
    InvoiceFieldDefinition,
    ItemTemplate,
    OrganizationCatalog,
    OrganizationCatalogEntry,
)
from apps.tenancy.context import tenant_context
from tests.factories import OrganizationFactory, UserFactory


@pytest.mark.django_db
def test_custom_field_engine_all_source_types_and_preview_api() -> None:
    org = OrganizationFactory(postal_code="06600")
    admin = UserFactory()

    with tenant_context(org.id):
        Membership.objects.create(
            user=admin,
            organization=org,
            portal_role=PortalRole.ADMIN,
            whatsapp_role=WhatsAppRole.NONE,
        )
        customer = Customer.objects.create(
            organization=org,
            rfc="AAA010101AA1",
            legal_name="Cliente Demo SA",
            tax_regime="601",
            postal_code="06600",
            email="cliente@demo.mx",
            internal_code="ACC-900",
            extra_attributes={"sales_rep": "Maria Lopez"},
        )
        template = ItemTemplate.objects.create(
            organization=org,
            name="Soporte",
            description="Soporte mensual",
            sku="SUP-01",
            sat_product_key="81112200",
            sat_unit_key="E48",
            default_unit_price="1000.00",
            tax_config={"iva_mode": "STANDARD_16", "apply_resico_isr_retention": False},
        )

    headers = {"HTTP_X_ORGANIZATION_ID": str(org.id)}
    client = APIClient()
    client.force_login(admin)

    # Create custom catalog + entry
    r_cat = client.post(
        "/api/custom-catalogs/",
        data={"slug": "branches", "name": "Sucursales", "description": "Company branches"},
        format="json",
        **headers,
    )
    assert r_cat.status_code == 201
    catalog_id = r_cat.json()["id"]

    r_entry = client.post(
        f"/api/custom-catalogs/{catalog_id}/entries/",
        data={"code": "CDMX-NTE", "label": "CDMX Norte", "display_order": 1},
        format="json",
        **headers,
    )
    assert r_entry.status_code == 201

    # 1. DB_ENTITY_FIELD
    assert (
        client.post(
            "/api/invoice-fields/",
            data={
                "key": "account_code",
                "label": "Cuenta Interna",
                "display_order": 1,
                "is_required": True,
                "source_type": FieldSourceType.DB_ENTITY_FIELD,
                "source_config": {
                    "field_path": "customer.internal_code",
                    "allow_user_override": True,
                },
                "target_mapping": FieldTargetMapping.INTERNAL_METADATA,
            },
            format="json",
            **headers,
        ).status_code
        == 201
    )

    # 2. DB_CATALOG_SELECT
    assert (
        client.post(
            "/api/invoice-fields/",
            data={
                "key": "branch",
                "label": "Sucursal",
                "display_order": 2,
                "is_required": True,
                "source_type": FieldSourceType.DB_CATALOG_SELECT,
                "source_config": {"catalog_id": catalog_id},
                "target_mapping": FieldTargetMapping.PDF_CUSTOM_SECTION,
            },
            format="json",
            **headers,
        ).status_code
        == 201
    )

    # 3. OPEN_FIELD with RE2 regex & PDF HTML escaping
    assert (
        client.post(
            "/api/invoice-fields/",
            data={
                "key": "purchase_order",
                "label": "Orden de Compra",
                "display_order": 3,
                "is_required": True,
                "source_type": FieldSourceType.OPEN_FIELD,
                "source_config": {
                    "data_type": "TEXT",
                    "max_length": 100,
                    "validator_preset": "NONE",
                    "custom_regex": r"^PO-[0-9]{4}$",
                },
                "target_mapping": FieldTargetMapping.PDF_CUSTOM_SECTION,
            },
            format="json",
            **headers,
        ).status_code
        == 201
    )

    # 4. FIXED_DEFAULT
    assert (
        client.post(
            "/api/invoice-fields/",
            data={
                "key": "origin_note",
                "label": "Origen",
                "display_order": 4,
                "is_required": True,
                "source_type": FieldSourceType.FIXED_DEFAULT,
                "source_config": {"default_value": "FacturaTexto Portal"},
                "target_mapping": FieldTargetMapping.EMAIL_METADATA,
            },
            format="json",
            **headers,
        ).status_code
        == 201
    )

    # 5. Customer extra_attributes allowlisted path
    assert (
        client.post(
            "/api/invoice-fields/",
            data={
                "key": "sales_rep",
                "label": "Vendedor",
                "display_order": 5,
                "is_required": False,
                "source_type": FieldSourceType.DB_ENTITY_FIELD,
                "source_config": {
                    "field_path": "customer.extra_attributes.sales_rep",
                    "allow_user_override": False,
                },
                "target_mapping": FieldTargetMapping.INTERNAL_METADATA,
            },
            format="json",
            **headers,
        ).status_code
        == 201
    )

    # Preview-validate resolves all 5 fields cleanly
    r_prev = client.post(
        "/api/invoice-fields/preview-validate/",
        data={
            "customer_id": str(customer.id),
            "item_template_id": str(template.id),
            "inputs": {
                "branch": "CDMX-NTE",
                "purchase_order": "PO-2026",
            },
        },
        format="json",
        **headers,
    )
    assert r_prev.status_code == 200
    resolved_map = {item["key"]: item for item in r_prev.json()["resolved"]}
    assert resolved_map["account_code"]["formatted_value"] == "ACC-900"
    assert resolved_map["branch"]["formatted_value"] == "CDMX-NTE"
    assert resolved_map["purchase_order"]["formatted_value"] == "PO-2026"
    assert resolved_map["origin_note"]["formatted_value"] == "FacturaTexto Portal"
    assert resolved_map["sales_rep"]["formatted_value"] == "Maria Lopez"

    # Invalid open field input fails validation
    r_bad_po = client.post(
        "/api/invoice-fields/preview-validate/",
        data={
            "customer_id": str(customer.id),
            "inputs": {"branch": "CDMX-NTE", "purchase_order": "BAD"},
        },
        format="json",
        **headers,
    )
    assert r_bad_po.status_code == 400


@pytest.mark.django_db
def test_custom_fields_reject_path_traversal_idor_and_redos() -> None:
    org_a = OrganizationFactory()
    org_b = OrganizationFactory()
    admin_a = UserFactory()

    with tenant_context(org_a.id):
        Membership.objects.create(
            user=admin_a,
            organization=org_a,
            portal_role=PortalRole.ADMIN,
            whatsapp_role=WhatsAppRole.NONE,
        )

    with tenant_context(org_b.id):
        cat_b = OrganizationCatalog.objects.create(
            organization=org_b,
            slug="secret-b",
            name="Secret B",
        )

    headers_a = {"HTTP_X_ORGANIZATION_ID": str(org_a.id)}
    client = APIClient()
    client.force_login(admin_a)

    # 1. Disallowed DB_ENTITY_FIELD traversal attempts blocked at definition time
    for bad_path in (
        "created_by__password",
        "user__password",
        "organization__provider_org_id",
        "organization.provider_org_id",
        "customer.extra_attributes.__class__",
        "customer.rfc; DROP TABLE customers_customer",
    ):
        r = client.post(
            "/api/invoice-fields/",
            data={
                "key": "evil_path",
                "label": "Evil",
                "source_type": FieldSourceType.DB_ENTITY_FIELD,
                "source_config": {"field_path": bad_path},
                "target_mapping": FieldTargetMapping.INTERNAL_METADATA,
            },
            format="json",
            **headers_a,
        )
        assert r.status_code == 400

    # Also verify runtime defense even if a corrupted definition existed in DB
    bad_def = InvoiceFieldDefinition(
        organization=org_a,
        key="corrupt_runtime",
        label="Corrupt",
        source_type=FieldSourceType.DB_ENTITY_FIELD,
        source_config={"field_path": "created_by__password"},
        target_mapping=FieldTargetMapping.INTERNAL_METADATA,
    )
    with pytest.raises(CustomFieldValidationError, match=r"prohibited|Disallowed"):
        CustomFieldEngine.resolve_fields(definitions=[bad_def], raw_inputs={}, organization=org_a)

    # 2. Cross-tenant catalog_id IDOR blocked on InvoiceFieldDefinition creation
    r_cross_cat = client.post(
        "/api/invoice-fields/",
        data={
            "key": "cross_branch",
            "label": "Cross Branch",
            "source_type": FieldSourceType.DB_CATALOG_SELECT,
            "source_config": {"catalog_id": str(cat_b.id)},
            "target_mapping": FieldTargetMapping.INTERNAL_METADATA,
        },
        format="json",
        **headers_a,
    )
    assert r_cross_cat.status_code == 400

    # Cross-tenant OrganizationCatalogEntry composite FK blocked at PostgreSQL layer
    with tenant_context(org_a.id), pytest.raises(IntegrityError), transaction.atomic():
        OrganizationCatalogEntry.objects.create(
            organization=org_a,
            catalog=cat_b,
            code="HACK",
            label="Hack",
        )

    # 3. Malicious ReDoS regexes rejected
    for bad_regex in ("(a+)+$", "([a-zA-Z]+)*", "(?P<a>x)(?=a)", "a" * 201):
        r_redos = client.post(
            "/api/invoice-fields/",
            data={
                "key": "redos_field",
                "label": "ReDoS",
                "source_type": FieldSourceType.OPEN_FIELD,
                "source_config": {
                    "data_type": "TEXT",
                    "max_length": 100,
                    "custom_regex": bad_regex,
                },
                "target_mapping": FieldTargetMapping.INTERNAL_METADATA,
            },
            format="json",
            **headers_a,
        )
        assert r_redos.status_code == 400


@pytest.mark.parametrize(
    "payload",
    [
        "<script>alert(1)</script>",
        '<iframe src="https://evil.test"></iframe>',
        '<img src="http://169.254.169.254/latest/meta-data/">',
        "PO-123' OR 1=1 --",
        "Line1\x00\x07\x1bLine2",
    ],
)
def test_pdf_and_email_targets_escape_html_and_strip_control_chars(payload: str) -> None:
    org = OrganizationFactory.build()
    field_pdf = InvoiceFieldDefinition(
        organization=org,
        key="notes_pdf",
        label="Notas",
        source_type=FieldSourceType.OPEN_FIELD,
        source_config={"data_type": "TEXT", "max_length": 500},
        target_mapping=FieldTargetMapping.PDF_CUSTOM_SECTION,
    )
    field_email = InvoiceFieldDefinition(
        organization=org,
        key="notes_email",
        label="Email",
        source_type=FieldSourceType.OPEN_FIELD,
        source_config={"data_type": "TEXT", "max_length": 500},
        target_mapping=FieldTargetMapping.EMAIL_METADATA,
    )
    resolved = CustomFieldEngine.resolve_fields(
        definitions=[field_pdf, field_email],
        raw_inputs={"notes_pdf": payload, "notes_email": payload},
        organization=org,
    )
    for k in ("notes_pdf", "notes_email"):
        val = resolved[k].formatted_value
        assert "<" not in val
        assert ">" not in val
        assert "\x00" not in val
        assert "\x1b" not in val


@given(arbitrary_text=st.text(min_size=0, max_size=600))
@settings(max_examples=1000)
def test_hypothesis_open_field_html_ssrf_control_char_fuzz(arbitrary_text: str) -> None:
    org = OrganizationFactory.build()
    field_def = InvoiceFieldDefinition(
        organization=org,
        key="open_fuzz",
        label="Fuzz",
        is_required=False,
        source_type=FieldSourceType.OPEN_FIELD,
        source_config={"data_type": "TEXT", "max_length": 500, "validator_preset": "NONE"},
        target_mapping=FieldTargetMapping.PDF_CUSTOM_SECTION,
    )
    try:
        res = CustomFieldEngine.resolve_fields(
            definitions=[field_def],
            raw_inputs={"open_fuzz": arbitrary_text},
            organization=org,
        )
    except CustomFieldValidationError:
        return

    # Verify format_target_value never emits raw HTML tags
    if "open_fuzz" in res:
        out = res["open_fuzz"].formatted_value
        assert "<" not in out
        assert ">" not in out
        assert '"' not in out
        assert "'" not in out
        assert all(ord(c) >= 32 and ord(c) != 127 for c in out)
        # Verify format_target_value never emits raw HTML tags
        assert "<script" not in format_target_value(arbitrary_text, "PDF_CUSTOM_SECTION").lower()


@pytest.mark.django_db
def test_custom_field_engine_comprehensive_branches_and_validation() -> None:
    import uuid

    org = OrganizationFactory(postal_code="64000")
    admin = UserFactory()
    with tenant_context(org.id):
        Membership.objects.create(
            user=admin,
            organization=org,
            portal_role=PortalRole.ADMIN,
            whatsapp_role=WhatsAppRole.NONE,
        )
        cust = Customer.objects.create(
            organization=org,
            rfc="XAXX010101000",
            legal_name="Publico General",
            tax_regime="616",
            postal_code="64000",
            email="pub@demo.mx",
            internal_code="INT-1",
            default_payment_form="01",
            default_cfdi_use="S01",
            credit_days=15,
            extra_attributes={"zone": "NORTE"},
        )
        tpl = ItemTemplate.objects.create(
            organization=org,
            name="Item",
            description="Desc",
            sku="SKU-77",
            sat_product_key="01010101",
            sat_unit_key="H87",
            default_unit_price="100.00",
            tax_config={"iva_mode": "EXEMPT", "apply_resico_isr_retention": False},
        )
        cat = OrganizationCatalog.objects.create(
            organization=org,
            slug="cost-centers",
            name="Centros de Costo",
        )
        OrganizationCatalogEntry.objects.create(
            organization=org,
            catalog=cat,
            code="CC-01",
            label="Centro 1",
        )
        inactive_cat = OrganizationCatalog.objects.create(
            organization=org,
            slug="inactive-cat",
            name="Inactivo",
            is_active=False,
        )

    # Validate definition config errors across all source types
    for bad_args in [
        ("DB_ENTITY_FIELD", "not-dict"),
        ("UNKNOWN_SOURCE", {}),
        ("DB_ENTITY_FIELD", {"field_path": ""}),
        ("DB_ENTITY_FIELD", {"field_path": "customer.internal_code", "extra": 1}),
        ("DB_ENTITY_FIELD", {"field_path": "customer.internal_code", "allow_user_override": "yes"}),
        ("DB_CATALOG_SELECT", {"catalog_id": "bad-uuid"}),
        ("DB_CATALOG_SELECT", {"catalog_id": str(cat.id), "extra": 1}),
        ("OPEN_FIELD", {"extra": 1}),
        ("OPEN_FIELD", {"data_type": "BOOL"}),
        ("OPEN_FIELD", {"min_length": -1}),
        ("OPEN_FIELD", {"max_length": 501}),
        ("OPEN_FIELD", {"min_length": 10, "max_length": 5}),
        ("OPEN_FIELD", {"validator_preset": "BAD_PRESET"}),
        ("OPEN_FIELD", {"custom_regex": 123}),
        ("OPEN_FIELD", {"custom_regex": "[unclosed"}),
        ("OPEN_FIELD", {"min_value": True}),
        ("OPEN_FIELD", {"min_value": "abc"}),
        ("OPEN_FIELD", {"min_value": "NaN"}),
        ("OPEN_FIELD", {"min_value": 10, "max_value": 5}),
        ("FIXED_DEFAULT", {"extra": 1}),
        ("FIXED_DEFAULT", {"default_value": ["list"]}),
        ("FIXED_DEFAULT", {"default_value": ""}),
    ]:
        with tenant_context(org.id), pytest.raises(CustomFieldValidationError):
            CustomFieldEngine.validate_definition_config(
                source_type=bad_args[0],
                source_config=bad_args[1],
                organization_id=org.id,
            )

    # Valid open field config with min/max bounds
    with tenant_context(org.id):
        cfg_num = CustomFieldEngine.validate_definition_config(
            source_type="OPEN_FIELD",
            source_config={
                "data_type": "NUMBER",
                "min_length": 1,
                "max_length": 10,
                "min_value": "1",
                "max_value": "100",
                "validator_preset": "NONE",
            },
            organization_id=org.id,
        )
        assert cfg_num["min_value"] == "1"

        # Resolve all allowlisted DB entity paths + presets + number/date/email types
        defs = [
            InvoiceFieldDefinition(
                organization=org,
                key="org_cp",
                label="Org CP",
                source_type="DB_ENTITY_FIELD",
                source_config={
                    "field_path": "organization.postal_code",
                    "allow_user_override": True,
                },
                target_mapping="INTERNAL_METADATA",
            ),
            InvoiceFieldDefinition(
                organization=org,
                key="sku_f",
                label="SKU",
                source_type="DB_ENTITY_FIELD",
                source_config={"field_path": "item_template.sku", "allow_user_override": False},
                target_mapping="ITEM_SKU",
            ),
            InvoiceFieldDefinition(
                organization=org,
                key="pf",
                label="FP",
                source_type="DB_ENTITY_FIELD",
                source_config={"field_path": "customer.default_payment_form"},
                target_mapping="CFDI_PAYMENT_FORM",
            ),
            InvoiceFieldDefinition(
                organization=org,
                key="cu",
                label="Uso",
                source_type="DB_ENTITY_FIELD",
                source_config={"field_path": "customer.default_cfdi_use"},
                target_mapping="CFDI_USE",
            ),
            InvoiceFieldDefinition(
                organization=org,
                key="cd",
                label="Credito",
                source_type="DB_ENTITY_FIELD",
                source_config={"field_path": "customer.credit_days"},
                target_mapping="INTERNAL_METADATA",
            ),
            InvoiceFieldDefinition(
                organization=org,
                key="ce",
                label="Email",
                source_type="DB_ENTITY_FIELD",
                source_config={"field_path": "customer.email"},
                target_mapping="EMAIL_METADATA",
            ),
            InvoiceFieldDefinition(
                organization=org,
                key="num_f",
                label="Num",
                source_type="OPEN_FIELD",
                source_config=cfg_num,
                target_mapping="INTERNAL_METADATA",
            ),
            InvoiceFieldDefinition(
                organization=org,
                key="date_f",
                label="Date",
                source_type="OPEN_FIELD",
                source_config={"data_type": "DATE", "max_length": 20},
                target_mapping="INTERNAL_METADATA",
            ),
            InvoiceFieldDefinition(
                organization=org,
                key="email_f",
                label="Email",
                source_type="OPEN_FIELD",
                source_config={"data_type": "EMAIL", "max_length": 100},
                target_mapping="EMAIL_METADATA",
            ),
            InvoiceFieldDefinition(
                organization=org,
                key="preset_f",
                label="Preset",
                source_type="OPEN_FIELD",
                source_config={"data_type": "TEXT", "validator_preset": "PO_NUMBER"},
                target_mapping="INTERNAL_METADATA",
            ),
        ]
        resolved = CustomFieldEngine.resolve_fields(
            definitions=defs,
            raw_inputs={
                "org_cp": "01000",
                "num_f": "42",
                "date_f": "2026-12-03",
                "email_f": "ops@empresa.mx",
                "preset_f": "PO/2026-01",
            },
            organization=org,
            customer=cust,
            item_template=tpl,
        )
        assert resolved["org_cp"].raw_value == "01000"
        assert resolved["sku_f"].raw_value == "SKU-77"
        assert resolved["pf"].raw_value == "01"
        assert resolved["cu"].raw_value == "S01"
        assert resolved["cd"].raw_value == "15"
        assert resolved["ce"].raw_value == "pub@demo.mx"
        assert resolved["num_f"].raw_value == "42"
        assert resolved["date_f"].raw_value == "2026-12-03"

        # Test runtime open-field, catalog, required, and non-dict error cases
        with pytest.raises(CustomFieldValidationError):
            CustomFieldEngine.resolve_fields(
                definitions=defs,
                raw_inputs=[],
                organization=org,  # type: ignore[arg-type]
            )
        with pytest.raises(CustomFieldValidationError):
            CustomFieldEngine.resolve_fields(
                definitions=[defs[6]], raw_inputs={"num_f": "0"}, organization=org
            )
        with pytest.raises(CustomFieldValidationError):
            CustomFieldEngine.resolve_fields(
                definitions=[defs[6]], raw_inputs={"num_f": "101"}, organization=org
            )
        with pytest.raises(CustomFieldValidationError):
            CustomFieldEngine.resolve_fields(
                definitions=[defs[6]], raw_inputs={"num_f": "not-num"}, organization=org
            )
        with pytest.raises(CustomFieldValidationError):
            CustomFieldEngine.resolve_fields(
                definitions=[defs[6]], raw_inputs={"num_f": "NaN"}, organization=org
            )
        with pytest.raises(CustomFieldValidationError):
            CustomFieldEngine.resolve_fields(
                definitions=[defs[7]], raw_inputs={"date_f": "bad-date"}, organization=org
            )
        with pytest.raises(CustomFieldValidationError):
            CustomFieldEngine.resolve_fields(
                definitions=[defs[8]], raw_inputs={"email_f": "bad-email"}, organization=org
            )
        with pytest.raises(CustomFieldValidationError):
            CustomFieldEngine.resolve_fields(
                definitions=[defs[9]], raw_inputs={"preset_f": "!!bad!!"}, organization=org
            )
        with pytest.raises(CustomFieldValidationError):
            CustomFieldEngine.resolve_fields(
                definitions=[
                    InvoiceFieldDefinition(
                        organization=org,
                        key="min_len",
                        label="MinLen",
                        source_type="OPEN_FIELD",
                        source_config={"data_type": "TEXT", "min_length": 5, "max_length": 10},
                    )
                ],
                raw_inputs={"min_len": "abc"},
                organization=org,
            )
        with pytest.raises(CustomFieldValidationError):
            CustomFieldEngine.resolve_fields(
                definitions=[
                    InvoiceFieldDefinition(
                        organization=org,
                        key="max_len",
                        label="MaxLen",
                        source_type="OPEN_FIELD",
                        source_config={"data_type": "TEXT", "max_length": 5},
                    )
                ],
                raw_inputs={"max_len": "123456"},
                organization=org,
            )
        with pytest.raises(CustomFieldValidationError):
            CustomFieldEngine.resolve_fields(
                definitions=[
                    InvoiceFieldDefinition(
                        organization=org,
                        key="huge_in",
                        label="Huge",
                        source_type="OPEN_FIELD",
                        source_config={"data_type": "TEXT", "max_length": 500},
                    )
                ],
                raw_inputs={"huge_in": "a" * 1005},
                organization=org,
            )
        with pytest.raises(CustomFieldValidationError):
            CustomFieldEngine.resolve_fields(
                definitions=[
                    InvoiceFieldDefinition(
                        organization=org,
                        key="req_f",
                        label="Req",
                        is_required=True,
                        source_type="OPEN_FIELD",
                        source_config={"data_type": "TEXT"},
                    )
                ],
                raw_inputs={},
                organization=org,
            )
        with pytest.raises(CustomFieldValidationError):
            CustomFieldEngine.resolve_fields(
                definitions=[
                    InvoiceFieldDefinition(
                        organization=org,
                        key="inact_cat",
                        label="Inact",
                        source_type="DB_CATALOG_SELECT",
                        source_config={"catalog_id": str(inactive_cat.id)},
                    )
                ],
                raw_inputs={"inact_cat": "X"},
                organization=org,
            )
        with pytest.raises(CustomFieldValidationError):
            CustomFieldEngine.resolve_fields(
                definitions=[
                    InvoiceFieldDefinition(
                        organization=org,
                        key="bad_entry",
                        label="BadEntry",
                        source_type="DB_CATALOG_SELECT",
                        source_config={"catalog_id": str(cat.id)},
                    )
                ],
                raw_inputs={"bad_entry": "NON_EXISTENT"},
                organization=org,
            )
        with pytest.raises(CustomFieldValidationError):
            CustomFieldEngine.resolve_fields(
                definitions=[
                    InvoiceFieldDefinition(
                        organization=org,
                        key="bad_src",
                        label="BadSrc",
                        source_type="UNKNOWN",
                        source_config={},
                    )
                ],
                raw_inputs={},
                organization=org,
            )
        # Verify organization.postal_code lookup without override + optional DB_CATALOG_SELECT
        opt_cat = InvoiceFieldDefinition(
            organization=org,
            key="opt_cat",
            label="OptCat",
            is_required=False,
            source_type="DB_CATALOG_SELECT",
            source_config={"catalog_id": str(cat.id)},
        )
        no_override_res = CustomFieldEngine.resolve_fields(
            definitions=[defs[0], opt_cat],
            raw_inputs={},
            organization=org,
            customer=cust,
        )
        assert no_override_res["org_cp"].raw_value == "64000"
        assert "opt_cat" not in no_override_res

        # Missing customer resolves entity path to empty string cleanly
        empty_res = CustomFieldEngine.resolve_fields(
            definitions=[defs[2]],
            raw_inputs={},
            organization=org,
            customer=None,
        )
        assert empty_res == {}
        # Fixed default exceeding max length raises error
        with pytest.raises(CustomFieldValidationError):
            CustomFieldEngine.resolve_fields(
                definitions=[
                    InvoiceFieldDefinition(
                        organization=org,
                        key="bad_fixed",
                        label="BadFixed",
                        source_type="FIXED_DEFAULT",
                        source_config={"default_value": "x" * 501},
                    )
                ],
                raw_inputs={},
                organization=org,
            )
        # Unused uuid check
        assert uuid.uuid4().version == 4
