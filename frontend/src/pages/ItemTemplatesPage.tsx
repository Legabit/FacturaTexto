import { useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ApiError,
  createItemTemplate,
  deleteItemTemplate,
  listItemTemplates,
} from "../api/client";
import { useAuth } from "../context/AuthContext";

export function ItemTemplatesPage() {
  const { activeOrgId, activeMembership } = useAuth();
  const queryClient = useQueryClient();
  const isAdmin = activeMembership?.portal_role === "ADMIN";
  const [error, setError] = useState<string | null>(null);
  const [form, setForm] = useState({
    name: "",
    description: "",
    sku: "",
    sat_product_key: "80101500",
    sat_unit_key: "E48",
    default_unit_price: "1000.00",
    iva_mode: "STANDARD_16" as "STANDARD_16" | "BORDER_8" | "ZERO" | "EXEMPT",
    apply_resico_isr_retention: false,
    ieps_type: "NONE" as "NONE" | "PERCENT" | "FIXED",
    ieps_rate: "0.00",
  });

  const { data: templates = [], isPending } = useQuery({
    queryKey: ["item-templates", activeOrgId],
    queryFn: () => listItemTemplates(),
    enabled: Boolean(activeOrgId),
  });

  const createMutation = useMutation({
    mutationFn: createItemTemplate,
    onSuccess: () => {
      setError(null);
      setForm((prev) => ({ ...prev, name: "", description: "", sku: "" }));
      void queryClient.invalidateQueries({ queryKey: ["item-templates", activeOrgId] });
    },
    onError: (err) => {
      setError(err instanceof ApiError ? err.message : "Error al crear plantilla");
    },
  });

  const deleteMutation = useMutation({
    mutationFn: deleteItemTemplate,
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["item-templates", activeOrgId] });
    },
  });

  function handleSubmit(e: FormEvent) {
    e.preventDefault();
    createMutation.mutate({
      name: form.name,
      description: form.description,
      sku: form.sku,
      sat_product_key: form.sat_product_key,
      sat_unit_key: form.sat_unit_key,
      default_unit_price: form.default_unit_price,
      tax_config: {
        iva_mode: form.iva_mode,
        apply_resico_isr_retention: form.apply_resico_isr_retention,
        ieps_type: form.ieps_type,
        ieps_rate: form.ieps_type === "NONE" ? "0.00" : form.ieps_rate,
      },
    });
  }

  return (
    <div className="space-y-6">
      <div className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
        <h1 className="text-xl font-bold text-slate-900">Plantillas de Conceptos (SAT + Impuestos)</h1>

        {error && (
          <p role="alert" className="mt-4 rounded-lg bg-rose-50 p-3 text-sm text-rose-700">
            {error}
          </p>
        )}

        {isAdmin && (
          <form onSubmit={handleSubmit} className="mt-6 grid grid-cols-1 gap-3 sm:grid-cols-4">
            <input
              aria-label="Nombre plantilla"
              placeholder="Nombre corto"
              required
              value={form.name}
              onChange={(e) => setForm({ ...form, name: e.target.value })}
              className="rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
            <input
              aria-label="Descripción CFDI"
              placeholder="Descripción en factura"
              required
              value={form.description}
              onChange={(e) => setForm({ ...form, description: e.target.value })}
              className="rounded-lg border border-slate-300 px-3 py-2 text-sm sm:col-span-2"
            />
            <input
              aria-label="SKU"
              placeholder="SKU"
              value={form.sku}
              onChange={(e) => setForm({ ...form, sku: e.target.value })}
              className="rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
            <input
              aria-label="ClaveProdServ"
              placeholder="ClaveProdServ (8 dígitos)"
              required
              value={form.sat_product_key}
              onChange={(e) => setForm({ ...form, sat_product_key: e.target.value })}
              className="rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
            <input
              aria-label="ClaveUnidad"
              placeholder="ClaveUnidad (ej. E48)"
              required
              value={form.sat_unit_key}
              onChange={(e) => setForm({ ...form, sat_unit_key: e.target.value })}
              className="rounded-lg border border-slate-300 px-3 py-2 text-sm uppercase"
            />
            <input
              aria-label="Precio unitario"
              placeholder="Precio unitario"
              required
              value={form.default_unit_price}
              onChange={(e) => setForm({ ...form, default_unit_price: e.target.value })}
              className="rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
            <select
              aria-label="Modo IVA"
              value={form.iva_mode}
              onChange={(e) =>
                setForm({
                  ...form,
                  iva_mode: e.target.value as "STANDARD_16" | "BORDER_8" | "ZERO" | "EXEMPT",
                })
              }
              className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
            >
              <option value="STANDARD_16">IVA 16%</option>
              <option value="BORDER_8">IVA Frontera 8%</option>
              <option value="ZERO">IVA 0%</option>
              <option value="EXEMPT">Exento</option>
            </select>

            <label className="flex items-center gap-2 text-sm text-slate-700">
              <input
                type="checkbox"
                checked={form.apply_resico_isr_retention}
                onChange={(e) =>
                  setForm({ ...form, apply_resico_isr_retention: e.target.checked })
                }
              />
              Retención RESICO 1.25% ISR
            </label>

            <select
              aria-label="Tipo IEPS"
              value={form.ieps_type}
              onChange={(e) =>
                setForm({
                  ...form,
                  ieps_type: e.target.value as "NONE" | "PERCENT" | "FIXED",
                })
              }
              className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
            >
              <option value="NONE">Sin IEPS</option>
              <option value="PERCENT">IEPS %</option>
              <option value="FIXED">IEPS Cuota fija</option>
            </select>

            {form.ieps_type !== "NONE" && (
              <input
                aria-label="Tasa o cuota IEPS"
                placeholder="Tasa/Cuota IEPS"
                value={form.ieps_rate}
                onChange={(e) => setForm({ ...form, ieps_rate: e.target.value })}
                className="rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
            )}

            <button
              type="submit"
              disabled={createMutation.isPending}
              className="rounded-lg bg-emerald-700 px-4 py-2 text-sm font-semibold text-white hover:bg-emerald-800"
            >
              Crear plantilla
            </button>
          </form>
        )}
      </div>

      <div className="overflow-hidden rounded-xl border border-slate-200 bg-white shadow-sm">
        {isPending ? (
          <p className="p-6 text-sm text-slate-600">Cargando plantillas...</p>
        ) : (
          <table className="min-w-full divide-y divide-slate-200 text-sm">
            <thead className="bg-slate-50 text-left text-xs font-semibold text-slate-600">
              <tr>
                <th className="px-4 py-3">Concepto</th>
                <th className="px-4 py-3">SAT</th>
                <th className="px-4 py-3">Subtotal / Total (1 u.)</th>
                {isAdmin && <th className="px-4 py-3">Acciones</th>}
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {templates.map((t) => (
                <tr key={t.id}>
                  <td className="px-4 py-3">
                    <div className="font-medium text-slate-900">{t.name}</div>
                    <div className="text-xs text-slate-500">{t.description}</div>
                  </td>
                  <td className="px-4 py-3 font-mono text-xs">
                    {t.sat_product_key} / {t.sat_unit_key}
                  </td>
                  <td className="px-4 py-3 text-xs">
                    Sub: ${t.sample_tax_preview.subtotal} | IVA: ${t.sample_tax_preview.iva_amount}{" "}
                    | ISR: ${t.sample_tax_preview.isr_retention_amount} | Total: $
                    {t.sample_tax_preview.total}
                  </td>
                  {isAdmin && (
                    <td className="px-4 py-3">
                      <button
                        type="button"
                        onClick={() => deleteMutation.mutate(t.id)}
                        className="text-xs font-medium text-rose-700 hover:underline"
                      >
                        Eliminar
                      </button>
                    </td>
                  )}
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </div>
  );
}
