import { QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { setupServer } from "msw/node";
import { MemoryRouter } from "react-router";
import { afterAll, afterEach, beforeAll, describe, expect, it } from "vitest";
import { AppRoutes, createAppQueryClient } from "./App";

const server = setupServer(
  http.get("/api/health/", () => {
    return HttpResponse.json({ status: "ok", database: "ok" });
  })
);

beforeAll(() => server.listen({ onUnhandledRequest: "error" }));
afterEach(() => server.resetHandlers());
afterAll(() => server.close());

function renderApp() {
  const queryClient = createAppQueryClient();
  return render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter initialEntries={["/"]}>
        <AppRoutes />
      </MemoryRouter>
    </QueryClientProvider>
  );
}

describe("HealthStatusCard", () => {
  it("shows loading state then renders backend health response", async () => {
    renderApp();
    expect(screen.getByRole("status")).toHaveTextContent("Checking backend health...");
    expect(await screen.findByText(/ok \/ db: ok/i)).toBeInTheDocument();
  });

  it("renders alert state when backend health endpoint fails", async () => {
    server.use(
      http.get("/api/health/", () => {
        return HttpResponse.json({ status: "degraded", database: "error" }, { status: 503 });
      })
    );

    renderApp();
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Health check failed with status 503"
    );
  });
});
