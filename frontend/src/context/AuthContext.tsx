import React, { createContext, useContext, useEffect, useState } from 'react';
import { apiRequest, getToken, setToken } from '../lib/api';
import type { AuthResponse, User } from '../types';

interface RegisterBusinessInput {
  business_name: string;
  email: string;
  full_name: string;
  password: string;
  country: string;
  state_region: string;
  city: string;
}

interface AuthContextValue {
  user: User | null;
  loading: boolean;
  needsSetup: boolean;
  login: (email: string, password: string) => Promise<void>;
  bootstrap: (email: string, fullName: string, password: string) => Promise<void>;
  registerBusiness: (input: RegisterBusinessInput) => Promise<void>;
  acceptInvite: (inviteToken: string, fullName: string, password: string) => Promise<void>;
  logout: () => Promise<void>;
  refreshUser: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export const AuthProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState(true);
  const [needsSetup, setNeedsSetup] = useState(false);

  const checkSession = async () => {
    try {
      const setup = await apiRequest<{ needs_setup: boolean }>('/auth/setup-status');
      setNeedsSetup(setup.needs_setup);
      if (!setup.needs_setup && getToken()) {
        const me = await apiRequest<User>('/auth/me');
        setUser(me);
      } else {
        setUser(null);
      }
    } catch {
      setToken(null);
      setUser(null);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    checkSession();
  }, []);

  const login = async (email: string, password: string) => {
    const res = await apiRequest<AuthResponse>('/auth/login', {
      method: 'POST',
      body: JSON.stringify({ email, password }),
    });
    setToken(res.access_token);
    setUser(res.user);
    setNeedsSetup(false);
  };

  const bootstrap = async (email: string, fullName: string, password: string) => {
    const res = await apiRequest<AuthResponse>('/auth/bootstrap', {
      method: 'POST',
      body: JSON.stringify({ email, full_name: fullName, password }),
    });
    setToken(res.access_token);
    setUser(res.user);
    setNeedsSetup(false);
  };

  const registerBusiness = async (input: RegisterBusinessInput) => {
    const res = await apiRequest<AuthResponse>('/auth/register-business', {
      method: 'POST',
      body: JSON.stringify(input),
    });
    setToken(res.access_token);
    setUser(res.user);
    setNeedsSetup(false);
  };

  const acceptInvite = async (inviteToken: string, fullName: string, password: string) => {
    const res = await apiRequest<AuthResponse>('/auth/accept-invite', {
      method: 'POST',
      body: JSON.stringify({ invite_token: inviteToken, full_name: fullName, password }),
    });
    setToken(res.access_token);
    setUser(res.user);
    setNeedsSetup(false);
  };

  const logout = async () => {
    try {
      await apiRequest('/auth/logout', { method: 'POST' });
    } catch {
      // discard token regardless
    }
    setToken(null);
    setUser(null);
  };

  const refreshUser = async () => {
    const me = await apiRequest<User>('/auth/me');
    setUser(me);
  };

  return (
    <AuthContext.Provider value={{ user, loading, needsSetup, login, bootstrap, registerBusiness, acceptInvite, logout, refreshUser }}>
      {children}
    </AuthContext.Provider>
  );
};

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error('useAuth must be used inside AuthProvider');
  return ctx;
}
