import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useState,
  type ReactNode,
} from 'react';
import { registerUnauthorizedHandler } from '../lib/api';

interface AuthState {
  token: string | null;
  user_id: string | null;
  email: string | null;
}

interface AuthContextValue extends AuthState {
  login: (token: string, userId: string, email: string) => void;
  logout: () => void;
}

const AuthContext = createContext<AuthContextValue | null>(null);

function readStoredAuth(): AuthState {
  return {
    token: localStorage.getItem('token'),
    user_id: localStorage.getItem('user_id'),
    email: localStorage.getItem('email'),
  };
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const [auth, setAuth] = useState<AuthState>(readStoredAuth);

  const login = useCallback((token: string, userId: string, email: string) => {
    localStorage.setItem('token', token);
    localStorage.setItem('user_id', userId);
    localStorage.setItem('email', email);
    setAuth({ token, user_id: userId, email });
  }, []);

  const logout = useCallback(() => {
    localStorage.removeItem('token');
    localStorage.removeItem('user_id');
    localStorage.removeItem('email');
    setAuth({ token: null, user_id: null, email: null });
  }, []);

  useEffect(() => {
    registerUnauthorizedHandler(logout);
  }, [logout]);

  return (
    <AuthContext.Provider value={{ ...auth, login, logout }}>
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error('useAuth must be used within AuthProvider');
  }
  return ctx;
}
