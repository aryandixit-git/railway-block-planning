import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";
import * as api from "./api";
import type { Role, User } from "./types";

type AuthStatus = "loading" | "authenticated" | "unauthenticated";

interface AuthContextValue {
  user: User | null;
  status: AuthStatus;
  /** Returns whether the account requires an MFA step on approval actions. */
  login: (username: string, password: string) => Promise<{ mfaRequired: boolean }>;
  logout: () => void;
  hasRole: (...roles: Role[]) => boolean;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [status, setStatus] = useState<AuthStatus>("loading");

  // On mount, if a token survived a refresh, restore the session via /auth/me.
  useEffect(() => {
    let cancelled = false;
    (async () => {
      if (!api.getToken()) {
        setStatus("unauthenticated");
        return;
      }
      try {
        const u = await api.me();
        if (!cancelled) {
          setUser(u);
          setStatus("authenticated");
        }
      } catch {
        if (!cancelled) {
          api.logout();
          setUser(null);
          setStatus("unauthenticated");
        }
      }
    })();
    return () => {
      cancelled = true;
    };
  }, []);

  // Any request that comes back 401 means the 15-minute token aged out (or was
  // revoked). api.request() clears the token and notifies here so the shell drops
  // back to the login screen instead of rendering panels that all read
  // "Not authenticated".
  useEffect(() => api.onUnauthorized(() => {
    setUser(null);
    setStatus("unauthenticated");
  }), []);

  const login = useCallback(async (username: string, password: string) => {
    const token = await api.login(username, password);
    const u = await api.me();
    setUser(u);
    setStatus("authenticated");
    return { mfaRequired: token.mfa_required || u.mfa_enabled };
  }, []);

  const logout = useCallback(() => {
    api.logout();
    setUser(null);
    setStatus("unauthenticated");
  }, []);

  const hasRole = useCallback(
    (...roles: Role[]) => !!user && roles.includes(user.role),
    [user]
  );

  const value = useMemo<AuthContextValue>(
    () => ({ user, status, login, logout, hasRole }),
    [user, status, login, logout, hasRole]
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used within <AuthProvider>");
  return ctx;
}
