import type { components } from "./schema";

export type HealthResponse = components["schemas"]["HealthResponse"];
export type AuthSession = components["schemas"]["AuthSession"];
export type MembershipSummary = components["schemas"]["MembershipSummary"];
export type RegisterOrganizationInput = components["schemas"]["RegisterOrganization"];
export type OrganizationProfile = components["schemas"]["OrganizationProfile"];
export type PatchedOrganizationProfile = components["schemas"]["PatchedOrganizationProfile"];
export type OrganizationLogoResponse = components["schemas"]["OrganizationLogoResponse"];
export type TeamMembership = components["schemas"]["TeamMembership"];
export type TeamMembershipCreate = components["schemas"]["TeamMembershipCreate"];
export type PatchedTeamMembershipUpdate = components["schemas"]["PatchedTeamMembershipUpdate"];
export type SupervisorOption = components["schemas"]["SupervisorOption"];
export type Customer = components["schemas"]["Customer"];
export type ItemTemplate = components["schemas"]["ItemTemplate"];
export type OrganizationCatalog = components["schemas"]["OrganizationCatalog"];
export type OrganizationCatalogEntry = components["schemas"]["OrganizationCatalogEntry"];
export type InvoiceFieldDefinition = components["schemas"]["InvoiceFieldDefinition"];
export type PortalRole = components["schemas"]["PortalRoleEnum"];
export type WhatsappRole = components["schemas"]["WhatsappRoleEnum"];
export type SourceType = components["schemas"]["SourceTypeEnum"];
export type TargetMapping = components["schemas"]["TargetMappingEnum"];
export type AppliesTo = components["schemas"]["AppliesToEnum"];

export class ApiError extends Error {
  status: number;
  payload: unknown;

  constructor(message: string, status: number, payload: unknown) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.payload = payload;
  }
}

let inMemoryCsrfToken = "";
let activeOrganizationId: string | null = null;

export function setCsrfToken(token: string): void {
  inMemoryCsrfToken = token;
}

export function setActiveOrganizationId(orgId: string | null): void {
  activeOrganizationId = orgId;
}

export function getActiveOrganizationId(): string | null {
  return activeOrganizationId;
}

export async function ensureCsrfToken(): Promise<string> {
  if (inMemoryCsrfToken) {
    return inMemoryCsrfToken;
  }
  const response = await fetch("/api/auth/csrf/", {
    method: "GET",
    headers: { Accept: "application/json" },
    credentials: "include",
  });
  if (!response.ok) {
    throw new ApiError("Failed to obtain CSRF token", response.status, null);
  }
  const data = (await response.json()) as { csrfToken?: string; csrf_token?: string };
  const token = data.csrfToken ?? data.csrf_token ?? "";
  inMemoryCsrfToken = token;
  return token;
}

function extractErrorMessage(payload: unknown, status: number): string {
  if (payload && typeof payload === "object") {
    const record = payload as Record<string, unknown>;
    if (typeof record.detail === "string") {
      return record.detail;
    }
    const firstKey = Object.keys(record)[0];
    if (firstKey) {
      const val = record[firstKey];
      if (Array.isArray(val) && typeof val[0] === "string") {
        return `${firstKey}: ${val[0]}`;
      }
      if (typeof val === "string") {
        return `${firstKey}: ${val}`;
      }
    }
  }
  return `Request failed with status ${status}`;
}

interface RequestOptions {
  method?: "GET" | "POST" | "PATCH" | "DELETE";
  body?: unknown;
  formData?: FormData;
  includeOrgHeader?: boolean;
  signal?: AbortSignal;
}

async function apiRequest<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const method = options.method ?? "GET";
  const headers: Record<string, string> = {
    Accept: "application/json",
  };

  if (options.includeOrgHeader !== false && activeOrganizationId) {
    headers["X-Organization-ID"] = activeOrganizationId;
  }

  let body: BodyInit | undefined;
  if (method !== "GET") {
    const csrf = await ensureCsrfToken();
    if (csrf) {
      headers["X-CSRFToken"] = csrf;
    }
    if (options.formData) {
      body = options.formData;
    } else if (options.body !== undefined) {
      headers["Content-Type"] = "application/json";
      body = JSON.stringify(options.body);
    }
  }

  const response = await fetch(path, {
    method,
    headers,
    credentials: "include",
    body,
    signal: options.signal,
  });

  if (response.status === 204) {
    return undefined as T;
  }

  const text = await response.text();
  const payload = text ? (JSON.parse(text) as unknown) : null;

  if (!response.ok) {
    throw new ApiError(extractErrorMessage(payload, response.status), response.status, payload);
  }

  return payload as T;
}

export async function fetchHealth(signal?: AbortSignal): Promise<HealthResponse> {
  const response = await fetch("/api/health/", {
    method: "GET",
    headers: { Accept: "application/json" },
    credentials: "include",
    signal,
  });
  if (!response.ok) {
    throw new Error(`Health check failed with status ${response.status}`);
  }
  return (await response.json()) as HealthResponse;
}

export async function fetchMe(): Promise<AuthSession> {
  const session = await apiRequest<AuthSession>("/api/auth/me/", { includeOrgHeader: false });
  inMemoryCsrfToken = session.csrf_token;
  return session;
}

export async function login(email: string, password: string): Promise<AuthSession> {
  const session = await apiRequest<AuthSession>("/api/auth/login/", {
    method: "POST",
    body: { email, password },
    includeOrgHeader: false,
  });
  inMemoryCsrfToken = session.csrf_token;
  return session;
}

export async function registerOrganization(
  input: RegisterOrganizationInput
): Promise<AuthSession> {
  const session = await apiRequest<AuthSession>("/api/auth/register/", {
    method: "POST",
    body: input,
    includeOrgHeader: false,
  });
  inMemoryCsrfToken = session.csrf_token;
  return session;
}

export async function logout(): Promise<void> {
  await apiRequest<void>("/api/auth/logout/", { method: "POST", includeOrgHeader: false });
  inMemoryCsrfToken = "";
}

export async function acceptInvite(input: {
  organization_id: string;
  token: string;
  password: string;
}): Promise<{ detail: string }> {
  return apiRequest<{ detail: string }>("/api/auth/accept-invite/", {
    method: "POST",
    body: input,
    includeOrgHeader: false,
  });
}

export async function getOrganizationProfile(): Promise<OrganizationProfile> {
  return apiRequest<OrganizationProfile>("/api/organization/");
}

export async function updateOrganizationProfile(
  patch: PatchedOrganizationProfile
): Promise<OrganizationProfile> {
  return apiRequest<OrganizationProfile>("/api/organization/", {
    method: "PATCH",
    body: patch,
  });
}

export async function uploadOrganizationLogo(file: File): Promise<OrganizationLogoResponse> {
  const formData = new FormData();
  formData.append("file", file);
  return apiRequest<OrganizationLogoResponse>("/api/organization/logo/", {
    method: "POST",
    formData,
  });
}

export async function listTeamMemberships(): Promise<TeamMembership[]> {
  return apiRequest<TeamMembership[]>("/api/team/memberships/");
}

export async function createTeamMembership(input: TeamMembershipCreate): Promise<TeamMembership> {
  return apiRequest<TeamMembership>("/api/team/memberships/", {
    method: "POST",
    body: input,
  });
}

export async function updateTeamMembership(
  membershipId: string,
  patch: PatchedTeamMembershipUpdate
): Promise<TeamMembership> {
  return apiRequest<TeamMembership>(`/api/team/memberships/${membershipId}/`, {
    method: "PATCH",
    body: patch,
  });
}

export async function deleteTeamMembership(membershipId: string): Promise<void> {
  return apiRequest<void>(`/api/team/memberships/${membershipId}/`, { method: "DELETE" });
}

export async function listSupervisors(): Promise<SupervisorOption[]> {
  return apiRequest<SupervisorOption[]>("/api/team/supervisors/");
}

export async function listCustomers(search = ""): Promise<Customer[]> {
  const query = search.trim() ? `?search=${encodeURIComponent(search.trim())}` : "";
  return apiRequest<Customer[]>(`/api/customers/${query}`);
}

export async function createCustomer(input: {
  rfc: string;
  legal_name: string;
  tax_regime: string;
  postal_code: string;
  email: string;
  internal_code?: string;
  default_payment_form?: string;
  default_cfdi_use?: string;
  credit_days?: number;
  extra_attributes?: Record<string, string | number | boolean>;
}): Promise<Customer> {
  return apiRequest<Customer>("/api/customers/", { method: "POST", body: input });
}

export async function deleteCustomer(customerId: string): Promise<void> {
  return apiRequest<void>(`/api/customers/${customerId}/`, { method: "DELETE" });
}

export async function listItemTemplates(search = ""): Promise<ItemTemplate[]> {
  const query = search.trim() ? `?search=${encodeURIComponent(search.trim())}` : "";
  return apiRequest<ItemTemplate[]>(`/api/item-templates/${query}`);
}

export async function createItemTemplate(input: {
  name: string;
  description: string;
  sku?: string;
  sat_product_key: string;
  sat_unit_key: string;
  default_unit_price: string;
  tax_config: {
    iva_mode: "STANDARD_16" | "BORDER_8" | "ZERO" | "EXEMPT";
    apply_resico_isr_retention: boolean;
    ieps_type: "NONE" | "PERCENT" | "FIXED";
    ieps_rate: string;
  };
}): Promise<ItemTemplate> {
  return apiRequest<ItemTemplate>("/api/item-templates/", { method: "POST", body: input });
}

export async function deleteItemTemplate(templateId: string): Promise<void> {
  return apiRequest<void>(`/api/item-templates/${templateId}/`, { method: "DELETE" });
}

export async function listCustomCatalogs(): Promise<OrganizationCatalog[]> {
  return apiRequest<OrganizationCatalog[]>("/api/custom-catalogs/");
}

export async function createCustomCatalog(input: {
  slug: string;
  name: string;
  description?: string;
}): Promise<OrganizationCatalog> {
  return apiRequest<OrganizationCatalog>("/api/custom-catalogs/", { method: "POST", body: input });
}

export async function listCatalogEntries(catalogId: string): Promise<OrganizationCatalogEntry[]> {
  return apiRequest<OrganizationCatalogEntry[]>(`/api/custom-catalogs/${catalogId}/entries/`);
}

export async function createCatalogEntry(
  catalogId: string,
  input: { code: string; label: string; display_order?: number }
): Promise<OrganizationCatalogEntry> {
  return apiRequest<OrganizationCatalogEntry>(`/api/custom-catalogs/${catalogId}/entries/`, {
    method: "POST",
    body: input,
  });
}

export async function listInvoiceFields(): Promise<InvoiceFieldDefinition[]> {
  return apiRequest<InvoiceFieldDefinition[]>("/api/invoice-fields/");
}

export async function createInvoiceField(input: {
  key: string;
  label: string;
  prompt_text?: string;
  applies_to?: AppliesTo;
  display_order?: number;
  is_required?: boolean;
  source_type: SourceType;
  source_config: Record<string, unknown>;
  target_mapping: TargetMapping;
}): Promise<InvoiceFieldDefinition> {
  return apiRequest<InvoiceFieldDefinition>("/api/invoice-fields/", {
    method: "POST",
    body: input,
  });
}

export async function deleteInvoiceField(fieldId: string): Promise<void> {
  return apiRequest<void>(`/api/invoice-fields/${fieldId}/`, { method: "DELETE" });
}
