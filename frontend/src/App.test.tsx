import { QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { setupServer } from "msw/node";
import { MemoryRouter } from "react-router";
import { afterAll, afterEach, beforeAll, describe, expect, it } from "vitest";
import { AppRoutes, createAppQueryClient } from "./App";
import { AuthProvider } from "./context/AuthContext";

const server = setupServer(
  http.get("/api/auth/me/", () => {
    return HttpResponse.json({ detail: "Not authenticated" }, { status: 403 });
  }),
  http.get("/api/health/", () => {
    return HttpResponse.json({ status: "ok", database: "ok" });
  })
);

beforeAll(() => server.listen({ onUnhandledRequest: "error" }));
afterEach(() => {
  server.resetHandlers();
  sessionStorage.clear();
});
afterAll(() => server.close());

function renderAt(path: string) {
  const queryClient = createAppQueryClient();
  return render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter initialEntries={[path]}>
        <AuthProvider>
          <AppRoutes />
        </AuthProvider>
      </MemoryRouter>
    </QueryClientProvider>
  );
}

describe("HealthStatusCard & AuthGuard", () => {
  it("shows loading state then renders backend health response", async () => {
    renderAt("/health");
    expect(screen.getByRole("status")).toHaveTextContent("Checking backend health...");
    expect(await screen.findByText(/ok \/ db: ok/i)).toBeInTheDocument();
  });

  it("renders alert state when backend health endpoint fails", async () => {
    server.use(
      http.get("/api/health/", () => {
        return HttpResponse.json({ status: "degraded", database: "error" }, { status: 503 });
      })
    );

    renderAt("/health");
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Health check failed with status 503"
    );
  });

  it("redirects unauthenticated user from protected route to /login", async () => {
    renderAt("/fiscal-profile");
    expect(await screen.findByRole("heading", { name: /iniciar sesión/i })).toBeInTheDocument();
  });
});
