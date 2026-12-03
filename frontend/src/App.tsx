import { QueryClient, QueryClientProvider, useQuery } from "@tanstack/react-query";
import { BrowserRouter, Route, Routes } from "react-router";
import { fetchHealth } from "./api/client";

function HealthStatusCard() {
  const { data, isPending, isError, error } = useQuery({
    queryKey: ["health"],
    queryFn: () => fetchHealth(),
    retry: false,
  });

  return (
    <main className="mx-auto flex min-h-screen max-w-xl flex-col justify-center px-6 py-12">
      <section className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
        <p className="text-xs font-semibold uppercase tracking-wider text-emerald-700">
          FacturaTexto
        </p>
        <h1 className="mt-1 text-2xl font-bold text-slate-900">
          Multi-Tenant CFDI 4.0 Portal
        </h1>
        <p className="mt-2 text-sm text-slate-600">
          Phase 0 platform bootstrap &amp; API contract verification.
        </p>

        <div className="mt-6 rounded-lg bg-slate-50 p-4 text-sm">
          {isPending && (
            <p className="text-slate-600" role="status">
              Checking backend health...
            </p>
          )}
          {isError && (
            <p className="font-medium text-rose-700" role="alert">
              Backend unavailable: {error instanceof Error ? error.message : "Unknown error"}
            </p>
          )}
          {data && (
            <div className="flex items-center justify-between">
              <span className="font-medium text-slate-700">API &amp; PostgreSQL Status</span>
              <span className="rounded-full bg-emerald-100 px-3 py-1 text-xs font-semibold text-emerald-800">
                {data.status} / db: {data.database}
              </span>
            </div>
          )}
        </div>
      </section>
    </main>
  );
}

export function AppRoutes() {
  return (
    <Routes>
      <Route path="/" element={<HealthStatusCard />} />
    </Routes>
  );
}

export function createAppQueryClient() {
  return new QueryClient({
    defaultOptions: {
      queries: {
        refetchOnWindowFocus: false,
      },
    },
  });
}

export default function App() {
  const queryClient = createAppQueryClient();
  return (
    <QueryClientProvider client={queryClient}>
      <BrowserRouter>
        <AppRoutes />
      </BrowserRouter>
    </QueryClientProvider>
  );
}
