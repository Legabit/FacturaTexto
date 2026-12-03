import { NavLink, Navigate, Outlet } from "react-router";
import { useAuth } from "../context/AuthContext";

const NAV_ITEMS = [
  { to: "/fiscal-profile", label: "Perfil Fiscal" },
  { to: "/team", label: "Equipo y Whitelist" },
  { to: "/customers", label: "Clientes Frecuentes" },
  { to: "/item-templates", label: "Plantillas de Conceptos" },
  { to: "/custom-fields", label: "Campos y Catálogos" },
];

export function ProtectedRoute() {
  const { user, isLoading } = useAuth();
  if (isLoading) {
    return (
      <div className="flex min-h-screen items-center justify-center text-sm text-slate-600">
        Cargando sesión...
      </div>
    );
  }
  if (!user) {
    return <Navigate to="/login" replace />;
  }
  return <Outlet />;
}

export function PortalLayout() {
  const { user, memberships, activeOrgId, activeMembership, switchOrganization, logout } =
    useAuth();

  return (
    <div className="min-h-screen bg-slate-50 md:flex">
      <aside className="w-full border-b border-slate-200 bg-white md:min-h-screen md:w-64 md:border-r md:border-b-0">
        <div className="border-b border-slate-200 px-5 py-4">
          <p className="text-xs font-semibold uppercase tracking-wider text-emerald-700">
            FacturaTexto
          </p>
          <p className="text-sm font-bold text-slate-900">Portal CFDI 4.0</p>
        </div>

        <nav className="space-y-1 p-3" aria-label="Navegación principal">
          {NAV_ITEMS.map((item) => (
            <NavLink
              key={item.to}
              to={item.to}
              className={({ isActive }) =>
                `block rounded-lg px-3 py-2 text-sm font-medium transition ${
                  isActive
                    ? "bg-emerald-50 text-emerald-800"
                    : "text-slate-700 hover:bg-slate-100"
                }`
              }
            >
              {item.label}
            </NavLink>
          ))}
        </nav>
      </aside>

      <div className="flex flex-1 flex-col">
        <header className="flex flex-wrap items-center justify-between gap-4 border-b border-slate-200 bg-white px-6 py-3">
          <div className="flex items-center gap-3">
            <label htmlFor="org-switcher" className="text-xs font-medium text-slate-600">
              Empresa activa
            </label>
            <select
              id="org-switcher"
              aria-label="Empresa activa"
              value={activeOrgId ?? ""}
              onChange={(e) => switchOrganization(e.target.value)}
              className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-sm text-slate-900"
            >
              {memberships.map((m) => (
                <option key={m.organization_id} value={m.organization_id}>
                  {m.organization_name} ({m.portal_role})
                </option>
              ))}
            </select>
            {activeMembership && (
              <span className="rounded-full bg-slate-100 px-2.5 py-0.5 text-xs font-medium text-slate-700">
                RFC: {activeMembership.organization_rfc || "Sin RFC"}
              </span>
            )}
          </div>

          <div className="flex items-center gap-3">
            <span className="text-xs text-slate-600">{user?.email}</span>
            <button
              type="button"
              onClick={() => void logout()}
              className="rounded-lg border border-slate-300 px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-100"
            >
              Cerrar sesión
            </button>
          </div>
        </header>

        <main className="flex-1 p-6">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
