import { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react';

import { configureClient, endpoints } from '../api/client.js';

const STORAGE_KEY = 'insurehub.session';
const AuthContext = createContext(null);

export function tokenExpiry(token) {
  try {
    const payload = JSON.parse(atob(token.split('.')[1].replace(/-/g, '+').replace(/_/g, '/')));
    return typeof payload.exp === 'number' ? payload.exp * 1000 : 0;
  } catch {
    return 0;
  }
}

function loadSession() {
  try {
    const saved = JSON.parse(sessionStorage.getItem(STORAGE_KEY) ?? 'null');
    if (saved?.token && tokenExpiry(saved.token) > Date.now()) return saved;
  } catch {
    /* corrupted storage: start fresh */
  }
  return { token: null, user: null };
}

export function AuthProvider({ children }) {
  const [session, setSession] = useState(loadSession);

  const save = useCallback((next) => {
    setSession(next);
    if (next.token) sessionStorage.setItem(STORAGE_KEY, JSON.stringify(next));
    else sessionStorage.removeItem(STORAGE_KEY);
  }, []);

  const logout = useCallback(() => save({ token: null, user: null }), [save]);

  useEffect(() => {
    configureClient({ tokenGetter: () => session.token, onUnauthorized: logout });
  }, [session.token, logout]);

  const login = useCallback(
    async (email, password) => {
      const res = await endpoints.login({ email, password });
      save({ token: res.access_token, user: res.user });
      return res.user;
    },
    [save],
  );

  const register = useCallback(
    async (body) => {
      const res = await endpoints.register(body);
      save({ token: res.access_token, user: res.user });
      return res.user;
    },
    [save],
  );

  const value = useMemo(
    () => ({
      user: session.user,
      token: session.token,
      isAuthenticated: Boolean(session.token),
      isAdmin: session.user?.role === 'admin',
      login,
      register,
      logout,
    }),
    [session, login, register, logout],
  );

  // Configure synchronously too, so the very first request after login carries the token.
  configureClient({ tokenGetter: () => session.token, onUnauthorized: logout });

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error('useAuth must be used inside <AuthProvider>');
  return ctx;
}
