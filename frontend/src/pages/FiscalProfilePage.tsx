import { useEffect, useState, type ChangeEvent, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ApiError,
  getOrganizationProfile,
  updateOrganizationProfile,
  uploadOrganizationLogo,
} from "../api/client";
import { useAuth } from "../context/AuthContext";

export function FiscalProfilePage() {
  const { activeOrgId, activeMembership } = useAuth();
  const queryClient = useQueryClient();
  const isAdmin = activeMembership?.portal_role === "ADMIN";

  const { data: profile, isPending } = useQuery({
    queryKey: ["organization", activeOrgId],
    queryFn: getOrganizationProfile,
    enabled: Boolean(activeOrgId),
  });

  const [form, setForm] = useState({
    name: "",
    rfc: "",
    tax_regime: "601",
    postal_code: "",
    reply_to_email: "",
    cc_email: "",
  });
  const [feedback, setFeedback] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (profile) {
      setForm({
        name: profile.name,
        rfc: profile.rfc ?? "",
        tax_regime: profile.tax_regime ?? "601",
        postal_code: profile.postal_code ?? "",
        reply_to_email: profile.reply_to_email ?? "",
        cc_email: profile.cc_email ?? "",
      });
    }
  }, [profile]);

  const updateMutation = useMutation({
    mutationFn: updateOrganizationProfile,
    onSuccess: (updated) => {
      queryClient.setQueryData(["organization", activeOrgId], updated);
      setError(null);
      setFeedback("Perfil fiscal actualizado.");
    },
    onError: (err) => {
      setFeedback(null);
      setError(err instanceof ApiError ? err.message : "Error al guardar perfil fiscal");
    },
  });

  const logoMutation = useMutation({
    mutationFn: uploadOrganizationLogo,
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["organization", activeOrgId] });
      setError(null);
      setFeedback("Logotipo actualizado.");
    },
    onError: (err) => {
      setFeedback(null);
      setError(err instanceof ApiError ? err.message : "Error al subir logotipo");
    },
  });

  function handleSubmit(e: FormEvent) {
    e.preventDefault();
    updateMutation.mutate(form);
  }

  function handleLogoChange(e: ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (file) {
      logoMutation.mutate(file);
    }
  }

  if (isPending) {
    return <p className="text-sm text-slate-600">Cargando perfil fiscal...</p>;
  }

  return (
    <div className="mx-auto max-w-3xl space-y-6">
      <div className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
        <h1 className="text-xl font-bold text-slate-900">Perfil Fiscal de la Organización</h1>
        <p className="mt-1 text-sm text-slate-600">
          Configura los datos fiscales CFDI 4.0 y correos de respuesta para envío de facturas.
        </p>

        <form onSubmit={handleSubmit} className="mt-6 space-y-4">
          <div>
            <label htmlFor="org-name" className="block text-sm font-medium text-slate-700">
              Razón social
            </label>
            <input
              id="org-name"
              disabled={!isAdmin}
              required
              value={form.name}
              onChange={(e) => setForm({ ...form, name: e.target.value })}
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm disabled:bg-slate-100"
            />
          </div>

          <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
            <div>
              <label htmlFor="org-rfc" className="block text-sm font-medium text-slate-700">
                RFC
              </label>
              <input
                id="org-rfc"
                disabled={!isAdmin}
                required
                value={form.rfc}
                onChange={(e) => setForm({ ...form, rfc: e.target.value })}
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm uppercase disabled:bg-slate-100"
              />
            </div>
            <div>
              <label htmlFor="org-regime" className="block text-sm font-medium text-slate-700">
                Régimen fiscal
              </label>
              <select
                id="org-regime"
                disabled={!isAdmin}
                value={form.tax_regime}
                onChange={(e) => setForm({ ...form, tax_regime: e.target.value })}
                className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm disabled:bg-slate-100"
              >
                <option value="601">601 - General de Ley PM</option>
                <option value="612">612 - PF Act. Empresarial</option>
                <option value="626">626 - RESICO</option>
              </select>
            </div>
            <div>
              <label htmlFor="org-cp" className="block text-sm font-medium text-slate-700">
                Código postal
              </label>
              <input
                id="org-cp"
                disabled={!isAdmin}
                required
                maxLength={5}
                value={form.postal_code}
                onChange={(e) => setForm({ ...form, postal_code: e.target.value })}
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm disabled:bg-slate-100"
              />
            </div>
          </div>

          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <div>
              <label htmlFor="org-reply" className="block text-sm font-medium text-slate-700">
                Correo Reply-To
              </label>
              <input
                id="org-reply"
                type="email"
                disabled={!isAdmin}
                value={form.reply_to_email}
                onChange={(e) => setForm({ ...form, reply_to_email: e.target.value })}
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm disabled:bg-slate-100"
              />
            </div>
            <div>
              <label htmlFor="org-cc" className="block text-sm font-medium text-slate-700">
                Correo CC contabilidad
              </label>
              <input
                id="org-cc"
                type="email"
                disabled={!isAdmin}
                value={form.cc_email}
                onChange={(e) => setForm({ ...form, cc_email: e.target.value })}
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm disabled:bg-slate-100"
              />
            </div>
          </div>

          {error && (
            <p role="alert" className="rounded-lg bg-rose-50 p-3 text-sm text-rose-700">
              {error}
            </p>
          )}
          {feedback && (
            <p role="status" className="rounded-lg bg-emerald-50 p-3 text-sm text-emerald-800">
              {feedback}
            </p>
          )}

          {isAdmin && (
            <button
              type="submit"
              disabled={updateMutation.isPending}
              className="rounded-lg bg-emerald-700 px-4 py-2 text-sm font-semibold text-white hover:bg-emerald-800 disabled:opacity-50"
            >
              {updateMutation.isPending ? "Guardando..." : "Guardar perfil fiscal"}
            </button>
          )}
        </form>
      </div>

      <div className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
        <h2 className="text-lg font-semibold text-slate-900">Logotipo para PDF</h2>
        <p className="mt-1 text-xs text-slate-600">PNG, JPEG o WebP (máximo 2 MB).</p>

        <div className="mt-4 flex flex-wrap items-center gap-4">
          {profile?.logo_url ? (
            <img
              src={profile.logo_url}
              alt="Logotipo de la empresa"
              className="h-16 w-16 rounded-lg border border-slate-200 object-contain"
            />
          ) : (
            <div className="flex h-16 w-16 items-center justify-center rounded-lg border border-dashed border-slate-300 text-xs text-slate-400">
              Sin logo
            </div>
          )}

          {isAdmin && (
            <div>
              <label htmlFor="logo-upload" className="sr-only">
                Subir logotipo
              </label>
              <input
                id="logo-upload"
                type="file"
                accept="image/png,image/jpeg,image/webp"
                onChange={handleLogoChange}
                className="text-sm text-slate-700"
              />
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
