import { useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ApiError,
  createCatalogEntry,
  createCustomCatalog,
  createInvoiceField,
  deleteInvoiceField,
  listCatalogEntries,
  listCustomCatalogs,
  listInvoiceFields,
  type SourceType,
  type TargetMapping,
} from "../api/client";
import { useAuth } from "../context/AuthContext";

const ALLOWLISTED_ENTITY_PATHS = [
  "customer.internal_code",
  "customer.default_payment_form",
  "customer.default_cfdi_use",
  "customer.credit_days",
  "customer.email",
  "item_template.sku",
  "organization.postal_code",
];

export function CustomFieldsPage() {
  const { activeOrgId, activeMembership } = useAuth();
  const queryClient = useQueryClient();
  const isAdmin = activeMembership?.portal_role === "ADMIN";

  const [selectedCatalogId, setSelectedCatalogId] = useState<string>("");
  const [catForm, setCatForm] = useState({ slug: "", name: "" });
  const [entryForm, setEntryForm] = useState({ code: "", label: "" });
  const [fieldError, setFieldError] = useState<string | null>(null);

  const [fieldForm, setFieldForm] = useState({
    key: "",
    label: "",
    display_order: 1,
    is_required: false,
    source_type: "OPEN_FIELD" as SourceType,
    target_mapping: "PDF_CUSTOM_SECTION" as TargetMapping,
    entity_path: "customer.internal_code",
    allow_user_override: true,
    catalog_id: "",
    open_data_type: "TEXT",
    open_max_length: 120,
    custom_regex: "",
    fixed_default_value: "",
  });

  const { data: catalogs = [] } = useQuery({
    queryKey: ["custom-catalogs", activeOrgId],
    queryFn: listCustomCatalogs,
    enabled: Boolean(activeOrgId),
  });

  const { data: entries = [] } = useQuery({
    queryKey: ["catalog-entries", activeOrgId, selectedCatalogId],
    queryFn: () => listCatalogEntries(selectedCatalogId),
    enabled: Boolean(activeOrgId && selectedCatalogId),
  });

  const { data: fields = [] } = useQuery({
    queryKey: ["invoice-fields", activeOrgId],
    queryFn: listInvoiceFields,
    enabled: Boolean(activeOrgId),
  });

  const createCatMutation = useMutation({
    mutationFn: createCustomCatalog,
    onSuccess: (created) => {
      setCatForm({ slug: "", name: "" });
      setSelectedCatalogId(created.id);
      void queryClient.invalidateQueries({ queryKey: ["custom-catalogs", activeOrgId] });
    },
  });

  const createEntryMutation = useMutation({
    mutationFn: (payload: { code: string; label: string }) =>
      createCatalogEntry(selectedCatalogId, payload),
    onSuccess: () => {
      setEntryForm({ code: "", label: "" });
      void queryClient.invalidateQueries({
        queryKey: ["catalog-entries", activeOrgId, selectedCatalogId],
      });
    },
  });

  const createFieldMutation = useMutation({
    mutationFn: createInvoiceField,
    onSuccess: () => {
      setFieldError(null);
      setFieldForm((prev) => ({ ...prev, key: "", label: "", custom_regex: "" }));
      void queryClient.invalidateQueries({ queryKey: ["invoice-fields", activeOrgId] });
    },
    onError: (err) => {
      setFieldError(err instanceof ApiError ? err.message : "Error al crear campo personalizado");
    },
  });

  const deleteFieldMutation = useMutation({
    mutationFn: deleteInvoiceField,
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["invoice-fields", activeOrgId] });
    },
  });

  function handleCreateField(e: FormEvent) {
    e.preventDefault();
    let source_config: Record<string, unknown> = {};
    if (fieldForm.source_type === "DB_ENTITY_FIELD") {
      source_config = {
        field_path: fieldForm.entity_path,
        allow_user_override: fieldForm.allow_user_override,
      };
    } else if (fieldForm.source_type === "DB_CATALOG_SELECT") {
      source_config = { catalog_id: fieldForm.catalog_id };
    } else if (fieldForm.source_type === "OPEN_FIELD") {
      source_config = {
        data_type: fieldForm.open_data_type,
        max_length: fieldForm.open_max_length,
        validator_preset: "NONE",
        ...(fieldForm.custom_regex ? { custom_regex: fieldForm.custom_regex } : {}),
      };
    } else {
      source_config = { default_value: fieldForm.fixed_default_value };
    }

    createFieldMutation.mutate({
      key: fieldForm.key,
      label: fieldForm.label,
      display_order: fieldForm.display_order,
      is_required: fieldForm.is_required,
      source_type: fieldForm.source_type,
      source_config,
      target_mapping: fieldForm.target_mapping,
    });
  }

  return (
    <div className="space-y-6">
      <section className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
        <h1 className="text-xl font-bold text-slate-900">Catálogos Personalizados</h1>
        {isAdmin && (
          <form
            onSubmit={(e) => {
              e.preventDefault();
              createCatMutation.mutate(catForm);
            }}
            className="mt-4 flex flex-wrap gap-3"
          >
            <input
              aria-label="Slug catálogo"
              placeholder="Slug (ej. sucursales)"
              required
              value={catForm.slug}
              onChange={(e) => setCatForm({ ...catForm, slug: e.target.value })}
              className="rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
            <input
              aria-label="Nombre catálogo"
              placeholder="Nombre (ej. Sucursales)"
              required
              value={catForm.name}
              onChange={(e) => setCatForm({ ...catForm, name: e.target.value })}
              className="rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
            <button
              type="submit"
              className="rounded-lg bg-emerald-700 px-4 py-2 text-sm font-semibold text-white"
            >
              Crear catálogo
            </button>
          </form>
        )}

        <div className="mt-4 flex flex-wrap items-center gap-3">
          <select
            aria-label="Seleccionar catálogo"
            value={selectedCatalogId}
            onChange={(e) => setSelectedCatalogId(e.target.value)}
            className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
          >
            <option value="">-- Selecciona un catálogo para ver entradas --</option>
            {catalogs.map((cat) => (
              <option key={cat.id} value={cat.id}>
                {cat.name} ({cat.slug})
              </option>
            ))}
          </select>

          {selectedCatalogId && isAdmin && (
            <form
              onSubmit={(e) => {
                e.preventDefault();
                createEntryMutation.mutate(entryForm);
              }}
              className="flex flex-wrap gap-2"
            >
              <input
                aria-label="Código entrada"
                placeholder="Código"
                required
                value={entryForm.code}
                onChange={(e) => setEntryForm({ ...entryForm, code: e.target.value })}
                className="rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
              />
              <input
                aria-label="Etiqueta entrada"
                placeholder="Etiqueta"
                required
                value={entryForm.label}
                onChange={(e) => setEntryForm({ ...entryForm, label: e.target.value })}
                className="rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
              />
              <button
                type="submit"
                className="rounded-lg bg-slate-800 px-3 py-1.5 text-sm font-medium text-white"
              >
                Agregar entrada
              </button>
            </form>
          )}
        </div>

        {selectedCatalogId && (
          <ul className="mt-3 flex flex-wrap gap-2">
            {entries.map((entry) => (
              <li
                key={entry.id}
                className="rounded-full bg-slate-100 px-3 py-1 text-xs text-slate-800"
              >
                {entry.code}: {entry.label}
              </li>
            ))}
          </ul>
        )}
      </section>

      <section className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
        <h2 className="text-xl font-bold text-slate-900">Constructor de Campos de Factura</h2>
        {fieldError && (
          <p role="alert" className="mt-3 rounded-lg bg-rose-50 p-3 text-sm text-rose-700">
            {fieldError}
          </p>
        )}

        {isAdmin && (
          <form onSubmit={handleCreateField} className="mt-4 grid grid-cols-1 gap-3 sm:grid-cols-3">
            <input
              aria-label="Clave del campo"
              placeholder="Clave slug (ej. orden_compra)"
              required
              value={fieldForm.key}
              onChange={(e) => setFieldForm({ ...fieldForm, key: e.target.value })}
              className="rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
            <input
              aria-label="Etiqueta visible"
              placeholder="Etiqueta visible"
              required
              value={fieldForm.label}
              onChange={(e) => setFieldForm({ ...fieldForm, label: e.target.value })}
              className="rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
            <select
              aria-label="Origen del campo"
              value={fieldForm.source_type}
              onChange={(e) =>
                setFieldForm({ ...fieldForm, source_type: e.target.value as SourceType })
              }
              className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
            >
              <option value="OPEN_FIELD">OPEN_FIELD</option>
              <option value="DB_ENTITY_FIELD">DB_ENTITY_FIELD</option>
              <option value="DB_CATALOG_SELECT">DB_CATALOG_SELECT</option>
              <option value="FIXED_DEFAULT">FIXED_DEFAULT</option>
            </select>

            {fieldForm.source_type === "DB_ENTITY_FIELD" && (
              <select
                aria-label="Ruta DB permitida"
                value={fieldForm.entity_path}
                onChange={(e) => setFieldForm({ ...fieldForm, entity_path: e.target.value })}
                className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
              >
                {ALLOWLISTED_ENTITY_PATHS.map((p) => (
                  <option key={p} value={p}>
                    {p}
                  </option>
                ))}
              </select>
            )}

            {fieldForm.source_type === "DB_CATALOG_SELECT" && (
              <select
                aria-label="Catálogo destino"
                required
                value={fieldForm.catalog_id}
                onChange={(e) => setFieldForm({ ...fieldForm, catalog_id: e.target.value })}
                className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
              >
                <option value="">-- Selecciona catálogo --</option>
                {catalogs.map((cat) => (
                  <option key={cat.id} value={cat.id}>
                    {cat.name}
                  </option>
                ))}
              </select>
            )}

            {fieldForm.source_type === "OPEN_FIELD" && (
              <>
                <select
                  aria-label="Tipo dato abierto"
                  value={fieldForm.open_data_type}
                  onChange={(e) => setFieldForm({ ...fieldForm, open_data_type: e.target.value })}
                  className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
                >
                  <option value="TEXT">TEXT</option>
                  <option value="NUMBER">NUMBER</option>
                  <option value="DATE">DATE</option>
                  <option value="EMAIL">EMAIL</option>
                </select>
                <input
                  aria-label="Regex RE2 opcional"
                  placeholder="Regex RE2 opcional (ej. ^PO-[0-9]{4}$)"
                  value={fieldForm.custom_regex}
                  onChange={(e) => setFieldForm({ ...fieldForm, custom_regex: e.target.value })}
                  className="rounded-lg border border-slate-300 px-3 py-2 text-sm"
                />
              </>
            )}

            {fieldForm.source_type === "FIXED_DEFAULT" && (
              <input
                aria-label="Valor fijo"
                placeholder="Valor fijo predeterminado"
                required
                value={fieldForm.fixed_default_value}
                onChange={(e) =>
                  setFieldForm({ ...fieldForm, fixed_default_value: e.target.value })
                }
                className="rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
            )}

            <select
              aria-label="Destino de salida"
              value={fieldForm.target_mapping}
              onChange={(e) =>
                setFieldForm({ ...fieldForm, target_mapping: e.target.value as TargetMapping })
              }
              className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
            >
              <option value="PDF_CUSTOM_SECTION">PDF_CUSTOM_SECTION</option>
              <option value="EMAIL_METADATA">EMAIL_METADATA</option>
              <option value="INTERNAL_METADATA">INTERNAL_METADATA</option>
              <option value="CFDI_SERIES">CFDI_SERIES</option>
              <option value="CFDI_EXTERNAL_ID">CFDI_EXTERNAL_ID</option>
              <option value="CFDI_CONDITIONS">CFDI_CONDITIONS</option>
            </select>

            <label className="flex items-center gap-2 text-sm text-slate-700">
              <input
                type="checkbox"
                checked={fieldForm.is_required}
                onChange={(e) => setFieldForm({ ...fieldForm, is_required: e.target.checked })}
              />
              Campo obligatorio
            </label>

            <button
              type="submit"
              className="rounded-lg bg-emerald-700 px-4 py-2 text-sm font-semibold text-white"
            >
              Guardar campo
            </button>
          </form>
        )}

        <table className="mt-6 min-w-full divide-y divide-slate-200 text-sm">
          <thead className="bg-slate-50 text-left text-xs font-semibold text-slate-600">
            <tr>
              <th className="px-4 py-2">Clave / Etiqueta</th>
              <th className="px-4 py-2">Origen</th>
              <th className="px-4 py-2">Destino</th>
              {isAdmin && <th className="px-4 py-2">Acciones</th>}
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {fields.map((f) => (
              <tr key={f.id}>
                <td className="px-4 py-2">
                  <span className="font-mono text-xs">{f.key}</span> — {f.label}
                </td>
                <td className="px-4 py-2 text-xs">{f.source_type}</td>
                <td className="px-4 py-2 text-xs">{f.target_mapping}</td>
                {isAdmin && (
                  <td className="px-4 py-2">
                    <button
                      type="button"
                      onClick={() => deleteFieldMutation.mutate(f.id)}
                      className="text-xs text-rose-700 hover:underline"
                    >
                      Eliminar
                    </button>
                  </td>
                )}
              </tr>
            ))}
          </tbody>
        </table>
      </section>
    </div>
  );
}
