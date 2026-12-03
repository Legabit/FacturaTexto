import { useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ApiError,
  createTeamMembership,
  listSupervisors,
  listTeamMemberships,
  updateTeamMembership,
  type PortalRole,
  type WhatsappRole,
} from "../api/client";
import { useAuth } from "../context/AuthContext";

export function TeamPage() {
  const { activeOrgId, activeMembership } = useAuth();
  const queryClient = useQueryClient();
  const isAdmin = activeMembership?.portal_role === "ADMIN";

  const { data: memberships = [], isPending } = useQuery({
    queryKey: ["team-memberships", activeOrgId],
    queryFn: listTeamMemberships,
    enabled: Boolean(activeOrgId),
  });

  const { data: supervisors = [] } = useQuery({
    queryKey: ["team-supervisors", activeOrgId],
    queryFn: listSupervisors,
    enabled: Boolean(activeOrgId),
  });

  const [form, setForm] = useState({
    email: "",
    full_name: "",
    phone_number: "",
    portal_role: "GENERATOR" as PortalRole,
    whatsapp_role: "GENERATOR" as WhatsappRole,
    supervisor_membership: "",
  });
  const [error, setError] = useState<string | null>(null);

  const createMutation = useMutation({
    mutationFn: createTeamMembership,
    onSuccess: () => {
      setError(null);
      setForm({
        email: "",
        full_name: "",
        phone_number: "",
        portal_role: "GENERATOR",
        whatsapp_role: "GENERATOR",
        supervisor_membership: "",
      });
      void queryClient.invalidateQueries({ queryKey: ["team-memberships", activeOrgId] });
      void queryClient.invalidateQueries({ queryKey: ["team-supervisors", activeOrgId] });
    },
    onError: (err) => {
      setError(err instanceof ApiError ? err.message : "Error al agregar miembro");
    },
  });

  const toggleActiveMutation = useMutation({
    mutationFn: ({ id, is_active }: { id: string; is_active: boolean }) =>
      updateTeamMembership(id, { is_active }),
    onSuccess: () => {
      setError(null);
      void queryClient.invalidateQueries({ queryKey: ["team-memberships", activeOrgId] });
      void queryClient.invalidateQueries({ queryKey: ["team-supervisors", activeOrgId] });
    },
    onError: (err) => {
      setError(err instanceof ApiError ? err.message : "Error al actualizar membresía");
    },
  });

  function handleSubmit(e: FormEvent) {
    e.preventDefault();
    createMutation.mutate({
      email: form.email,
      full_name: form.full_name,
      phone_number: form.phone_number || null,
      portal_role: form.portal_role,
      whatsapp_role: form.whatsapp_role,
      supervisor_membership: form.supervisor_membership || null,
      send_invite: true,
    });
  }

  return (
    <div className="space-y-6">
      <div className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
        <h1 className="text-xl font-bold text-slate-900">Equipo y Whitelist WhatsApp</h1>
        <p className="mt-1 text-sm text-slate-600">
          Cada Generador debe estar vinculado 1-a-1 con exactamente un Supervisor activo.
        </p>

        {error && (
          <p role="alert" className="mt-4 rounded-lg bg-rose-50 p-3 text-sm text-rose-700">
            {error}
          </p>
        )}

        {isAdmin && (
          <form onSubmit={handleSubmit} className="mt-6 grid grid-cols-1 gap-3 sm:grid-cols-3">
            <input
              aria-label="Correo del miembro"
              placeholder="Correo electrónico"
              type="email"
              required
              value={form.email}
              onChange={(e) => setForm({ ...form, email: e.target.value })}
              className="rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
            <input
              aria-label="Nombre completo"
              placeholder="Nombre completo"
              value={form.full_name}
              onChange={(e) => setForm({ ...form, full_name: e.target.value })}
              className="rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
            <input
              aria-label="Teléfono WhatsApp"
              placeholder="WhatsApp (ej. 5512345678)"
              value={form.phone_number}
              onChange={(e) => setForm({ ...form, phone_number: e.target.value })}
              className="rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />

            <select
              aria-label="Rol Portal"
              value={form.portal_role}
              onChange={(e) => setForm({ ...form, portal_role: e.target.value as PortalRole })}
              className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
            >
              <option value="ADMIN">Portal: ADMIN</option>
              <option value="SUPERVISOR">Portal: SUPERVISOR</option>
              <option value="GENERATOR">Portal: GENERATOR</option>
              <option value="VIEWER">Portal: VIEWER</option>
              <option value="NONE">Portal: NONE</option>
            </select>

            <select
              aria-label="Rol WhatsApp"
              value={form.whatsapp_role}
              onChange={(e) =>
                setForm({ ...form, whatsapp_role: e.target.value as WhatsappRole })
              }
              className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
            >
              <option value="SUPERVISOR">WhatsApp: SUPERVISOR</option>
              <option value="GENERATOR">WhatsApp: GENERATOR</option>
              <option value="NONE">WhatsApp: NONE</option>
            </select>

            <select
              aria-label="Supervisor asignado"
              value={form.supervisor_membership}
              onChange={(e) => setForm({ ...form, supervisor_membership: e.target.value })}
              className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
            >
              <option value="">-- Supervisor (requerido si Generador) --</option>
              {supervisors.map((sup) => (
                <option key={sup.id} value={sup.id}>
                  {sup.full_name || sup.email}
                </option>
              ))}
            </select>

            <div className="sm:col-span-3">
              <button
                type="submit"
                disabled={createMutation.isPending}
                className="rounded-lg bg-emerald-700 px-4 py-2 text-sm font-semibold text-white hover:bg-emerald-800"
              >
                Agregar miembro
              </button>
            </div>
          </form>
        )}
      </div>

      <div className="overflow-hidden rounded-xl border border-slate-200 bg-white shadow-sm">
        {isPending ? (
          <p className="p-6 text-sm text-slate-600">Cargando equipo...</p>
        ) : (
          <table className="min-w-full divide-y divide-slate-200 text-sm">
            <thead className="bg-slate-50 text-left text-xs font-semibold text-slate-600">
              <tr>
                <th className="px-4 py-3">Usuario</th>
                <th className="px-4 py-3">WhatsApp</th>
                <th className="px-4 py-3">Roles</th>
                <th className="px-4 py-3">Supervisor 1-a-1</th>
                <th className="px-4 py-3">Estado</th>
                {isAdmin && <th className="px-4 py-3">Acciones</th>}
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {memberships.map((m) => (
                <tr key={m.id}>
                  <td className="px-4 py-3">
                    <div className="font-medium text-slate-900">{m.full_name || m.email}</div>
                    <div className="text-xs text-slate-500">{m.email}</div>
                  </td>
                  <td className="px-4 py-3 text-slate-700">{m.phone_number ?? "-"}</td>
                  <td className="px-4 py-3 text-xs">
                    Portal: {m.portal_role} / WA: {m.whatsapp_role}
                  </td>
                  <td className="px-4 py-3 text-xs text-slate-700">
                    {m.supervisor_email ?? "-"}
                  </td>
                  <td className="px-4 py-3">
                    <span
                      className={`rounded-full px-2 py-0.5 text-xs font-medium ${
                        m.is_active
                          ? "bg-emerald-100 text-emerald-800"
                          : "bg-slate-100 text-slate-600"
                      }`}
                    >
                      {m.is_active ? "Activo" : "Inactivo"}
                    </span>
                  </td>
                  {isAdmin && (
                    <td className="px-4 py-3">
                      <button
                        type="button"
                        onClick={() =>
                          toggleActiveMutation.mutate({ id: m.id, is_active: !m.is_active })
                        }
                        className="text-xs font-medium text-slate-700 underline hover:text-slate-900"
                      >
                        {m.is_active ? "Desactivar" : "Reactivar"}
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
