import { useState, type FormEvent } from "react";
import { Link, useSearchParams } from "react-router";
import { acceptInvite, ApiError } from "../api/client";

export function AcceptInvitePage() {
  const [params] = useSearchParams();
  const orgId = params.get("org") ?? "";
  const token = params.get("token") ?? "";
  const [password, setPassword] = useState("");
  const [statusMessage, setStatusMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setStatusMessage(null);
    try {
      const res = await acceptInvite({ organization_id: orgId, token, password });
      setStatusMessage(res.detail);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "No se pudo activar la invitación");
    }
  }

  return (
    <main className="mx-auto flex min-h-screen max-w-md flex-col justify-center px-6 py-12">
      <section className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
        <h1 className="text-xl font-bold text-slate-900">Activar cuenta</h1>
        <form onSubmit={(e) => void handleSubmit(e)} className="mt-4 space-y-4">
          <div>
            <label htmlFor="invite-password" className="block text-sm font-medium text-slate-700">
              Nueva contraseña
            </label>
            <input
              id="invite-password"
              type="password"
              required
              minLength={12}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
          </div>
          {error && (
            <p role="alert" className="rounded-lg bg-rose-50 p-3 text-sm text-rose-700">
              {error}
            </p>
          )}
          {statusMessage && (
            <p role="status" className="rounded-lg bg-emerald-50 p-3 text-sm text-emerald-800">
              {statusMessage}{" "}
              <Link to="/login" className="font-semibold underline">
                Ir a iniciar sesión
              </Link>
            </p>
          )}
          <button
            type="submit"
            disabled={!orgId || !token}
            className="w-full rounded-lg bg-emerald-700 px-4 py-2 text-sm font-semibold text-white hover:bg-emerald-800 disabled:opacity-50"
          >
            Definir contraseña
          </button>
        </form>
      </section>
    </main>
  );
}
