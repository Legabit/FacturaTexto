import { QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { setupServer } from "msw/node";
import { MemoryRouter } from "react-router";
import { afterAll, afterEach, beforeAll, describe, expect, it } from "vitest";
import { AppRoutes, createAppQueryClient } from "./App";
import { setCsrfToken } from "./api/client";
import { AuthProvider } from "./context/AuthContext";

const ORG_1 = "11111111-1111-4111-8111-111111111111";
const ORG_2 = "22222222-2222-4222-8222-222222222222";
const SUP_1 = "33333333-3333-4333-8333-333333333333";

const sessionPayload = {
  user: {
    id: "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
    email: "admin@empresa.mx",
    full_name: "Admin Demo",
    phone_number: "+525512345678",
  },
  memberships: [
    {
      id: SUP_1,
      organization_id: ORG_1,
      organization_name: "Empresa Uno SA",
      organization_rfc: "EUN010101AA1",
      portal_role: "ADMIN",
      whatsapp_role: "SUPERVISOR",
      is_active: true,
    },
    {
      id: "44444444-4444-4444-8444-444444444444",
      organization_id: ORG_2,
      organization_name: "Empresa Dos SA",
      organization_rfc: "EDO020202BB2",
      portal_role: "ADMIN",
      whatsapp_role: "NONE",
      is_active: true,
    },
  ],
  csrf_token: "csrf-token-123",
};

const orgHeaderLog: Array<string | null> = [];
let customersStore = [
  {
    id: "cust-1",
    rfc: "AAA010101AA1",
    legal_name: "Cliente Uno",
    tax_regime: "601",
    postal_code: "06600",
    email: "c1@test.mx",
    internal_code: "C01",
    default_payment_form: "03",
    default_cfdi_use: "G03",
    credit_days: 15,
    extra_attributes: {},
    is_active: true,
    created_at: "2026-12-03T00:00:00Z",
    updated_at: "2026-12-03T00:00:00Z",
  },
];
let templatesStore: Array<Record<string, unknown>> = [];
let catalogsStore: Array<Record<string, unknown>> = [];
let entriesStore: Array<Record<string, unknown>> = [];
let fieldsStore: Array<Record<string, unknown>> = [];

const server = setupServer(
  http.get("/api/auth/csrf/", () => HttpResponse.json({ csrfToken: "csrf-token-123" })),
  http.get("/api/auth/me/", () => HttpResponse.json(sessionPayload)),
  http.post("/api/auth/login/", () => HttpResponse.json(sessionPayload)),
  http.post("/api/auth/register/", () => HttpResponse.json(sessionPayload, { status: 201 })),
  http.post("/api/auth/logout/", () => new HttpResponse(null, { status: 204 })),
  http.post("/api/auth/accept-invite/", () =>
    HttpResponse.json({ detail: "Password configured successfully." })
  ),
  http.get("/api/organization/", ({ request }) => {
    const orgId = request.headers.get("X-Organization-ID");
    orgHeaderLog.push(orgId);
    return HttpResponse.json({
      id: orgId ?? ORG_1,
      name: orgId === ORG_2 ? "Empresa Dos SA" : "Empresa Uno SA",
      rfc: orgId === ORG_2 ? "EDO020202BB2" : "EUN010101AA1",
      tax_regime: "626",
      postal_code: "06600",
      reply_to_email: "facturas@empresa.mx",
      cc_email: "",
      logo_s3_key: "",
      logo_url: null,
      billing_status: "TRIAL",
      is_active: true,
      created_at: "2026-12-03T00:00:00Z",
      updated_at: "2026-12-03T00:00:00Z",
    });
  }),
  http.patch("/api/organization/", async ({ request }) => {
    const body = (await request.json()) as Record<string, unknown>;
    return HttpResponse.json({
      id: ORG_1,
      name: body.name ?? "Empresa Uno SA",
      rfc: body.rfc ?? "EUN010101AA1",
      tax_regime: body.tax_regime ?? "626",
      postal_code: body.postal_code ?? "06600",
      reply_to_email: body.reply_to_email ?? "",
      cc_email: body.cc_email ?? "",
      logo_s3_key: "",
      logo_url: null,
      billing_status: "TRIAL",
      is_active: true,
      created_at: "2026-12-03T00:00:00Z",
      updated_at: "2026-12-03T00:00:00Z",
    });
  }),
  http.post("/api/organization/logo/", () =>
    HttpResponse.json({
      logo_s3_key: `tenants/${ORG_1}/assets/logo.png`,
      logo_url: "http://127.0.0.1:4566/bucket/logo.png",
    })
  ),
  http.get("/api/team/memberships/", () =>
    HttpResponse.json([
      {
        id: SUP_1,
        user_id: "u1",
        email: "admin@empresa.mx",
        full_name: "Admin Demo",
        phone_number: "+525512345678",
        portal_role: "ADMIN",
        whatsapp_role: "SUPERVISOR",
        supervisor_membership: null,
        supervisor_email: null,
        is_active: true,
        created_at: "2026-12-03T00:00:00Z",
        updated_at: "2026-12-03T00:00:00Z",
      },
    ])
  ),
  http.get("/api/team/supervisors/", () =>
    HttpResponse.json([
      {
        id: SUP_1,
        email: "admin@empresa.mx",
        full_name: "Admin Demo",
        portal_role: "ADMIN",
        whatsapp_role: "SUPERVISOR",
      },
    ])
  ),
  http.post("/api/team/memberships/", async ({ request }) => {
    const body = (await request.json()) as Record<string, unknown>;
    return HttpResponse.json(
      {
        id: "m-new",
        user_id: "u-new",
        email: body.email,
        full_name: body.full_name ?? "",
        phone_number: "+525599990000",
        portal_role: body.portal_role,
        whatsapp_role: body.whatsapp_role,
        supervisor_membership: body.supervisor_membership ?? null,
        supervisor_email: "admin@empresa.mx",
        is_active: true,
        created_at: "2026-12-03T00:00:00Z",
        updated_at: "2026-12-03T00:00:00Z",
      },
      { status: 201 }
    );
  }),
  http.patch("/api/team/memberships/:id/", () =>
    HttpResponse.json(
      { detail: "Cannot deactivate or demote a Supervisor while active Generators remain linked." },
      { status: 400 }
    )
  ),
  http.get("/api/customers/", ({ request }) => {
    const url = new URL(request.url);
    const search = (url.searchParams.get("search") ?? "").toLowerCase();
    const list = search
      ? customersStore.filter((c) => c.legal_name.toLowerCase().includes(search))
      : customersStore;
    return HttpResponse.json(list);
  }),
  http.post("/api/customers/", async ({ request }) => {
    const body = (await request.json()) as Record<string, unknown>;
    const created = {
      id: "cust-2",
      rfc: String(body.rfc).toUpperCase(),
      legal_name: String(body.legal_name),
      tax_regime: String(body.tax_regime),
      postal_code: String(body.postal_code),
      email: String(body.email),
      internal_code: String(body.internal_code ?? ""),
      default_payment_form: "03",
      default_cfdi_use: "G03",
      credit_days: 0,
      extra_attributes: {},
      is_active: true,
      created_at: "2026-12-03T00:00:00Z",
      updated_at: "2026-12-03T00:00:00Z",
    };
    customersStore = [...customersStore, created];
    return HttpResponse.json(created, { status: 201 });
  }),
  http.delete("/api/customers/:id/", ({ params }) => {
    customersStore = customersStore.filter((c) => c.id !== params.id);
    return new HttpResponse(null, { status: 204 });
  }),
  http.get("/api/item-templates/", () => HttpResponse.json(templatesStore)),
  http.post("/api/item-templates/", async ({ request }) => {
    const body = (await request.json()) as Record<string, unknown>;
    const created = {
      id: "tpl-1",
      ...body,
      sample_tax_preview: {
        subtotal: "1000.00",
        ieps_amount: "80.00",
        iva_amount: "172.80",
        isr_retention_amount: "12.50",
        total: "1240.30",
      },
      is_active: true,
      created_at: "2026-12-03T00:00:00Z",
      updated_at: "2026-12-03T00:00:00Z",
    };
    templatesStore = [...templatesStore, created];
    return HttpResponse.json(created, { status: 201 });
  }),
  http.delete("/api/item-templates/:id/", () => {
    templatesStore = [];
    return new HttpResponse(null, { status: 204 });
  }),
  http.get("/api/custom-catalogs/", () => HttpResponse.json(catalogsStore)),
  http.post("/api/custom-catalogs/", async ({ request }) => {
    const body = (await request.json()) as Record<string, unknown>;
    const created = {
      id: "cat-1",
      slug: body.slug,
      name: body.name,
      description: "",
      is_active: true,
      entry_count: 0,
      created_at: "2026-12-03T00:00:00Z",
      updated_at: "2026-12-03T00:00:00Z",
    };
    catalogsStore = [...catalogsStore, created];
    return HttpResponse.json(created, { status: 201 });
  }),
  http.get("/api/custom-catalogs/:catId/entries/", () => HttpResponse.json(entriesStore)),
  http.post("/api/custom-catalogs/:catId/entries/", async ({ request }) => {
    const body = (await request.json()) as Record<string, unknown>;
    const created = {
      id: "ent-1",
      catalog_id: "cat-1",
      code: body.code,
      label: body.label,
      metadata: {},
      display_order: 0,
      is_active: true,
      created_at: "2026-12-03T00:00:00Z",
      updated_at: "2026-12-03T00:00:00Z",
    };
    entriesStore = [...entriesStore, created];
    return HttpResponse.json(created, { status: 201 });
  }),
  http.get("/api/invoice-fields/", () => HttpResponse.json(fieldsStore)),
  http.post("/api/invoice-fields/", async ({ request }) => {
    const body = (await request.json()) as Record<string, unknown>;
    const created = {
      id: `fld-${fieldsStore.length + 1}`,
      ...body,
      is_active: true,
      created_at: "2026-12-03T00:00:00Z",
      updated_at: "2026-12-03T00:00:00Z",
    };
    fieldsStore = [...fieldsStore, created];
    return HttpResponse.json(created, { status: 201 });
  }),
  http.delete("/api/invoice-fields/:id/", ({ params }) => {
    fieldsStore = fieldsStore.filter((f) => f.id !== params.id);
    return new HttpResponse(null, { status: 204 });
  })
);

beforeAll(() => server.listen({ onUnhandledRequest: "error" }));
afterEach(() => {
  server.resetHandlers();
  sessionStorage.clear();
  setCsrfToken("");
  orgHeaderLog.length = 0;
  templatesStore = [];
  catalogsStore = [];
  entriesStore = [];
  fieldsStore = [];
});
afterAll(() => server.close());

function renderPortal(path: string) {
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

describe("Phase 1 Portal Workflows", () => {
  it("handles login, register, accept-invite, and logout", async () => {
    server.use(
      http.get("/api/auth/me/", () => HttpResponse.json({ detail: "unauth" }, { status: 403 }))
    );

    renderPortal("/login");
    expect(await screen.findByRole("heading", { name: /iniciar sesión/i })).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText(/correo electrónico/i), {
      target: { value: "admin@empresa.mx" },
    });
    fireEvent.change(screen.getByLabelText(/contraseña/i), {
      target: { value: "StrongPassword!2026" },
    });
    fireEvent.click(screen.getByRole("button", { name: /entrar/i }));

    expect(
      await screen.findByRole("heading", { name: /perfil fiscal de la organización/i })
    ).toBeInTheDocument();

    // Logout returns to /login
    fireEvent.click(screen.getByRole("button", { name: /cerrar sesión/i }));
    expect(await screen.findByRole("heading", { name: /iniciar sesión/i })).toBeInTheDocument();
  });

  it("registers a new organization and accepts team invites", async () => {
    server.use(
      http.get("/api/auth/me/", () => HttpResponse.json({ detail: "unauth" }, { status: 403 }))
    );

    renderPortal("/register");
    fireEvent.change(await screen.findByLabelText(/nombre completo/i), {
      target: { value: "Fundador" },
    });
    fireEvent.change(screen.getByLabelText(/correo electrónico/i), {
      target: { value: "nuevo@empresa.mx" },
    });
    fireEvent.change(screen.getByLabelText(/contraseña/i), {
      target: { value: "StrongPassword!2026" },
    });
    fireEvent.change(screen.getByLabelText(/razón social/i), {
      target: { value: "Nueva Org SA" },
    });
    fireEvent.change(screen.getByLabelText(/^rfc$/i), { target: { value: "NOR010101AA1" } });
    fireEvent.change(screen.getByLabelText(/código postal/i), { target: { value: "06600" } });
    fireEvent.click(screen.getByRole("button", { name: /crear cuenta/i }));

    expect(
      await screen.findByRole("heading", { name: /perfil fiscal de la organización/i })
    ).toBeInTheDocument();

    renderPortal(`/accept-invite?org=${ORG_1}&token=raw-token-123`);
    fireEvent.change(await screen.findByLabelText(/nueva contraseña/i), {
      target: { value: "InvitePassword!2026" },
    });
    fireEvent.click(screen.getByRole("button", { name: /definir contraseña/i }));
    expect(await screen.findByRole("status")).toHaveTextContent(
      "Password configured successfully."
    );
  });

  it("updates fiscal profile, uploads logo, and switches X-Organization-ID cleanly", async () => {
    renderPortal("/fiscal-profile");
    expect(await screen.findByDisplayValue("Empresa Uno SA")).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText(/razón social/i), {
      target: { value: "Empresa Uno Actualizada SA" },
    });
    fireEvent.click(screen.getByRole("button", { name: /guardar perfil fiscal/i }));
    expect(await screen.findByRole("status")).toHaveTextContent("Perfil fiscal actualizado.");

    const file = new File([new Uint8Array([137, 80, 78, 71])], "logo.png", { type: "image/png" });
    fireEvent.change(screen.getByLabelText(/subir logotipo/i), { target: { files: [file] } });
    expect(await screen.findByRole("status")).toHaveTextContent("Logotipo actualizado.");

    // Switch org updates X-Organization-ID header on subsequent fetch
    fireEvent.change(screen.getByLabelText(/empresa activa/i), { target: { value: ORG_2 } });
    await waitFor(() => expect(orgHeaderLog).toContain(ORG_2));
    expect(await screen.findByDisplayValue("Empresa Dos SA")).toBeInTheDocument();
  });

  it("manages team 1-to-1 supervisors and displays backend governance errors", async () => {
    renderPortal("/team");
    expect(await screen.findByText("admin@empresa.mx")).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText(/correo del miembro/i), {
      target: { value: "gen@empresa.mx" },
    });
    fireEvent.change(screen.getByLabelText(/supervisor asignado/i), {
      target: { value: SUP_1 },
    });
    fireEvent.click(screen.getByRole("button", { name: /agregar miembro/i }));

    await waitFor(() => expect(screen.getByLabelText(/correo del miembro/i)).toHaveValue(""));

    fireEvent.click(screen.getByRole("button", { name: /desactivar/i }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Cannot deactivate or demote a Supervisor"
    );
  });

  it("creates, searches, and deletes customers and RESICO/IEPS item templates", async () => {
    renderPortal("/customers");
    expect(await screen.findByText("Cliente Uno")).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText(/rfc cliente/i), { target: { value: "BBB010101BB1" } });
    fireEvent.change(screen.getByLabelText(/razón social cliente/i), {
      target: { value: "Cliente Nuevo" },
    });
    fireEvent.change(screen.getByLabelText(/correo cliente/i), { target: { value: "n@c.mx" } });
    fireEvent.change(screen.getByLabelText(/código postal cliente/i), { target: { value: "06600" } });
    fireEvent.click(screen.getByRole("button", { name: /agregar cliente/i }));

    expect(await screen.findByText("Cliente Nuevo")).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText(/buscar clientes/i), { target: { value: "Nuevo" } });
    expect(await screen.findByText("Cliente Nuevo")).toBeInTheDocument();
    expect(screen.queryByText("Cliente Uno")).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /eliminar/i }));
    await waitFor(() => expect(screen.queryByText("Cliente Nuevo")).not.toBeInTheDocument());

    // Item templates
    renderPortal("/item-templates");
    fireEvent.change(await screen.findByLabelText(/nombre plantilla/i), {
      target: { value: "Flete IEPS" },
    });
    fireEvent.change(screen.getByLabelText(/descripción cfdi/i), {
      target: { value: "Flete con IEPS y RESICO" },
    });
    fireEvent.click(screen.getByLabelText(/retención resico/i));
    fireEvent.change(screen.getByLabelText(/tipo ieps/i), { target: { value: "PERCENT" } });
    fireEvent.change(screen.getByLabelText(/tasa o cuota ieps/i), { target: { value: "0.08" } });
    fireEvent.click(screen.getByRole("button", { name: /crear plantilla/i }));

    expect(await screen.findByText("Flete IEPS")).toBeInTheDocument();
    expect(screen.getByText(/Total: \$1240\.30/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /eliminar/i }));
    await waitFor(() => expect(screen.queryByText("Flete IEPS")).not.toBeInTheDocument());
  });

  it("creates custom catalogs, entries, and all 4 InvoiceFieldDefinition types", async () => {
    renderPortal("/custom-fields");
    fireEvent.change(await screen.findByLabelText(/slug catálogo/i), {
      target: { value: "sucursales" },
    });
    fireEvent.change(screen.getByLabelText(/nombre catálogo/i), {
      target: { value: "Sucursales" },
    });
    fireEvent.click(screen.getByRole("button", { name: /crear catálogo/i }));

    expect(await screen.findByRole("option", { name: /Sucursales \(sucursales\)/ })).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText(/código entrada/i), { target: { value: "CDMX" } });
    fireEvent.change(screen.getByLabelText(/etiqueta entrada/i), {
      target: { value: "Ciudad de Mexico" },
    });
    fireEvent.click(screen.getByRole("button", { name: /agregar entrada/i }));
    expect(await screen.findByText(/CDMX: Ciudad de Mexico/)).toBeInTheDocument();

    // 1. OPEN_FIELD with RE2 regex
    fireEvent.change(screen.getByLabelText(/clave del campo/i), { target: { value: "po_num" } });
    fireEvent.change(screen.getByLabelText(/etiqueta visible/i), { target: { value: "OC" } });
    fireEvent.change(screen.getByLabelText(/regex re2 opcional/i), {
      target: { value: "^PO-[0-9]{4}$" },
    });
    fireEvent.click(screen.getByRole("button", { name: /guardar campo/i }));
    expect(await screen.findByText(/po_num/)).toBeInTheDocument();

    // 2. DB_ENTITY_FIELD
    fireEvent.change(screen.getByLabelText(/origen del campo/i), {
      target: { value: "DB_ENTITY_FIELD" },
    });
    fireEvent.change(screen.getByLabelText(/clave del campo/i), { target: { value: "acct" } });
    fireEvent.change(screen.getByLabelText(/etiqueta visible/i), { target: { value: "Cuenta" } });
    fireEvent.click(screen.getByRole("button", { name: /guardar campo/i }));
    expect(await screen.findByText(/acct/)).toBeInTheDocument();

    // 3. DB_CATALOG_SELECT
    fireEvent.change(screen.getByLabelText(/origen del campo/i), {
      target: { value: "DB_CATALOG_SELECT" },
    });
    fireEvent.change(screen.getByLabelText(/catálogo destino/i), { target: { value: "cat-1" } });
    fireEvent.change(screen.getByLabelText(/clave del campo/i), { target: { value: "branch" } });
    fireEvent.change(screen.getByLabelText(/etiqueta visible/i), {
      target: { value: "Sucursal" },
    });
    fireEvent.click(screen.getByRole("button", { name: /guardar campo/i }));
    expect(await screen.findByText(/branch/)).toBeInTheDocument();

    // 4. FIXED_DEFAULT
    fireEvent.change(screen.getByLabelText(/origen del campo/i), {
      target: { value: "FIXED_DEFAULT" },
    });
    fireEvent.change(screen.getByLabelText(/valor fijo/i), { target: { value: "WEB" } });
    fireEvent.change(screen.getByLabelText(/clave del campo/i), { target: { value: "origin" } });
    fireEvent.change(screen.getByLabelText(/etiqueta visible/i), { target: { value: "Origen" } });
    fireEvent.click(screen.getByRole("button", { name: /guardar campo/i }));
    expect(await screen.findByText(/origin/)).toBeInTheDocument();

    // Delete first field
    const deleteButtons = screen.getAllByRole("button", { name: /eliminar/i });
    fireEvent.click(deleteButtons[0]!);
    await waitFor(() => expect(screen.queryByText(/po_num/)).not.toBeInTheDocument());
  });
});
