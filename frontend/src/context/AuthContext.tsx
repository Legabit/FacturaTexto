import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";
import { useQueryClient } from "@tanstack/react-query";
import {
  fetchMe,
  login as apiLogin,
  logout as apiLogout,
  registerOrganization as apiRegisterOrganization,
  setActiveOrganizationId,
  type AuthSession,
  type MembershipSummary,
  type RegisterOrganizationInput,
} from "../api/client";

const ORG_STORAGE_KEY = "facturatexto_active_org_id";

interface AuthContextValue {
  user: AuthSession["user"] | null;
  memberships: MembershipSummary[];
  activeOrgId: string | null;
  activeMembership: MembershipSummary | null;
  isLoading: boolean;
  login: (email: string, password: string) => Promise<void>;
  register: (input: RegisterOrganizationInput) => Promise<void>;
  logout: () => Promise<void>;
  switchOrganization: (orgId: string) => void;
}

const AuthContext = createContext<AuthContextValue | null>(null);

function pickActiveOrgId(memberships: MembershipSummary[], preferred: string | null): string | null {
  if (preferred && memberships.some((m) => m.organization_id === preferred)) {
    return preferred;
  }
  return memberships[0]?.organization_id ?? null;
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient();
  const [user, setUser] = useState<AuthSession["user"] | null>(null);
  const [memberships, setMemberships] = useState<MembershipSummary[]>([]);
  const [activeOrgId, setActiveOrgState] = useState<string | null>(null);
  const [isLoading, setIsLoading] = useState(true);

  const applySession = useCallback((session: AuthSession) => {
    const stored = sessionStorage.getItem(ORG_STORAGE_KEY);
    const chosen = pickActiveOrgId(session.memberships, stored);
    if (chosen) {
      sessionStorage.setItem(ORG_STORAGE_KEY, chosen);
    } else {
      sessionStorage.removeItem(ORG_STORAGE_KEY);
    }
    setActiveOrganizationId(chosen);
    setActiveOrgState(chosen);
    setUser(session.user);
    setMemberships(session.memberships);
  }, []);

  useEffect(() => {
    let active = true;
    fetchMe()
      .then((session) => {
        if (active) {
          applySession(session);
        }
      })
      .catch(() => {
        if (active) {
          setActiveOrganizationId(null);
          setUser(null);
          setMemberships([]);
        }
      })
      .finally(() => {
        if (active) {
          setIsLoading(false);
        }
      });
    return () => {
      active = false;
    };
  }, [applySession]);

  const login = useCallback(
    async (email: string, password: string) => {
      const session = await apiLogin(email, password);
      queryClient.clear();
      applySession(session);
    },
    [applySession, queryClient]
  );

  const register = useCallback(
    async (input: RegisterOrganizationInput) => {
      const session = await apiRegisterOrganization(input);
      queryClient.clear();
      applySession(session);
    },
    [applySession, queryClient]
  );

  const logout = useCallback(async () => {
    await apiLogout();
    sessionStorage.removeItem(ORG_STORAGE_KEY);
    setActiveOrganizationId(null);
    setActiveOrgState(null);
    setUser(null);
    setMemberships([]);
    queryClient.clear();
  }, [queryClient]);

  const switchOrganization = useCallback(
    (orgId: string) => {
      if (!memberships.some((m) => m.organization_id === orgId)) {
        return;
      }
      sessionStorage.setItem(ORG_STORAGE_KEY, orgId);
      setActiveOrganizationId(orgId);
      setActiveOrgState(orgId);
      queryClient.clear();
    },
    [memberships, queryClient]
  );

  const activeMembership =
    memberships.find((m) => m.organization_id === activeOrgId) ?? null;

  return (
    <AuthContext.Provider
      value={{
        user,
        memberships,
        activeOrgId,
        activeMembership,
        isLoading,
        login,
        register,
        logout,
        switchOrganization,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error("useAuth must be used inside AuthProvider");
  }
  return ctx;
}
