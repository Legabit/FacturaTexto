import { useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ApiError, createCustomer, deleteCustomer, listCustomers } from "../api/client";
import { useAuth } from "../context/AuthContext";

export function CustomersPage() {
  const { activeOrgId, activeMembership } = useAuth();
  const queryClient = useQueryClient();
  const isAdmin = activeMembership?.portal_role === "ADMIN";
  const [search, setSearch] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [form, setForm] = useState({
    rfc: "",
    legal_name: "",
    tax_regime: "601",
    postal_code: "",
    email: "",
    internal_code: "",
    default_payment_form: "03",
    default_cfdi_use: "G03",
    credit_days: 0,
  });

  const { data: customers = [], isPending } = useQuery({
    queryKey: ["customers", activeOrgId, search],
    queryFn: () => listCustomers(search),
    enabled: Boolean(activeOrgId),
  });

  const createMutation = useMutation({
    mutationFn: createCustomer,
    onSuccess: () => {
      setError(null);
      setForm({
        rfc: "",
        legal_name: "",
        tax_regime: "601",
        postal_code: "",
        email: "",
        internal_code: "",
        default_payment_form: "03",
        default_cfdi_use: "G03",
        credit_days: 0,
      });
      void queryClient.invalidateQueries({ queryKey: ["customers", activeOrgId] });
    },
    onError: (err) => {
      setError(err instanceof ApiError ? err.message : "Error al crear cliente");
    },
  });

  const deleteMutation = useMutation({
    mutationFn: deleteCustomer,
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["customers", activeOrgId] });
    },
  });

  function handleSubmit(e: FormEvent) {
    e.preventDefault();
    createMutation.mutate(form);
  }

  return (
    <div className="space-y-6">
      <div className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <h1 className="text-xl font-bold text-slate-900">Clientes Frecuentes</h1>
          <input
            aria-label="Buscar clientes"
            placeholder="Buscar por RFC, razón social o código..."
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            className="w-full max-w-xs rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
          />
        </div>

        {error && (
          <p role="alert" className="mt-4 rounded-lg bg-rose-50 p-3 text-sm text-rose-700">
            {error}
          </p>
        )}

        {isAdmin && (
          <form onSubmit={handleSubmit} className="mt-6 grid grid-cols-1 gap-3 sm:grid-cols-4">
            <input
              aria-label="RFC cliente"
              placeholder="RFC"
              required
              value={form.rfc}
              onChange={(e) => setForm({ ...form, rfc: e.target.value })}
              className="rounded-lg border border-slate-300 px-3 py-2 text-sm uppercase"
            />
            <input
              aria-label="Razón social cliente"
              placeholder="Razón social"
              required
              value={form.legal_name}
              onChange={(e) => setForm({ ...form, legal_name: e.target.value })}
              className="rounded-lg border border-slate-300 px-3 py-2 text-sm sm:col-span-2"
            />
            <input
              aria-label="Correo cliente"
              placeholder="Correo electrónico"
              type="email"
              required
              value={form.email}
              onChange={(e) => setForm({ ...form, email: e.target.value })}
              className="rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
            <input
              aria-label="Régimen fiscal cliente"
              placeholder="Régimen (ej. 601)"
              required
              value={form.tax_regime}
              onChange={(e) => setForm({ ...form, tax_regime: e.target.value })}
              className="rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
            <input
              aria-label="Código postal cliente"
              placeholder="CP (5 dígitos)"
              required
              maxLength={5}
              value={form.postal_code}
              onChange={(e) => setForm({ ...form, postal_code: e.target.value })}
              className="rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
            <input
              aria-label="Código interno"
              placeholder="Código interno"
              value={form.internal_code}
              onChange={(e) => setForm({ ...form, internal_code: e.target.value })}
              className="rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
            <button
              type="submit"
              disabled={createMutation.isPending}
              className="rounded-lg bg-emerald-700 px-4 py-2 text-sm font-semibold text-white hover:bg-emerald-800"
            >
              Agregar cliente
            </button>
          </form>
        )}
      </div>

      <div className="overflow-hidden rounded-xl border border-slate-200 bg-white shadow-sm">
        {isPending ? (
          <p className="p-6 text-sm text-slate-600">Cargando clientes...</p>
        ) : (
          <table className="min-w-full divide-y divide-slate-200 text-sm">
            <thead className="bg-slate-50 text-left text-xs font-semibold text-slate-600">
              <tr>
                <th className="px-4 py-3">Razón social</th>
                <th className="px-4 py-3">RFC</th>
                <th className="px-4 py-3">Régimen / CP</th>
                <th className="px-4 py-3">Código interno</th>
                {isAdmin && <th className="px-4 py-3">Acciones</th>}
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {customers.map((c) => (
                <tr key={c.id}>
                  <td className="px-4 py-3">
                    <div className="font-medium text-slate-900">{c.legal_name}</div>
                    <div className="text-xs text-slate-500">{c.email}</div>
                  </td>
                  <td className="px-4 py-3 font-mono text-xs">{c.rfc}</td>
                  <td className="px-4 py-3 text-xs">
                    {c.tax_regime} / {c.postal_code}
                  </td>
                  <td className="px-4 py-3 text-xs">{c.internal_code || "-"}</td>
                  {isAdmin && (
                    <td className="px-4 py-3">
                      <button
                        type="button"
                        onClick={() => deleteMutation.mutate(c.id)}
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
