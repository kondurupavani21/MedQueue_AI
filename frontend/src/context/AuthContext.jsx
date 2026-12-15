
import React, {
  createContext,
  useContext,
  useState,
  useEffect,
  useCallback,
} from 'react';
import api from '../services/api';
import { removeCurrentUser } from '../utils/storage';

const AuthContext = createContext(null);

function normalizeUser(user) {
  if (!user) return null;

  return {
    ...user,
    id: user.user_id || user.id,
    name: user.full_name || user.name,
    email: user.email,
    role: user.role,
    department: user.department || 'General Medicine',
  };
}

function clearSession() {
  localStorage.removeItem('token');
  localStorage.removeItem('access_token');
  removeCurrentUser();
}

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null);
  const [loading, setLoading] = useState(true);

  // Restore session only after validating the JWT with the backend.
  useEffect(() => {
    let active = true;

    async function restoreSession() {
      const token =
        localStorage.getItem('token') ||
        localStorage.getItem('access_token');

      if (!token) {
        removeCurrentUser();
        if (active) setLoading(false);
        return;
      }

      try {
        const profile = await api.getProfile();

        if (active) {
          setUser(normalizeUser(profile));
        }
      } catch (error) {
        clearSession();
        if (active) setUser(null);
      } finally {
        if (active) setLoading(false);
      }
    }

    restoreSession();

    return () => {
      active = false;
    };
  }, []);

  const login = useCallback(async (email, password) => {
    try {
      const response = await api.login(email, password);

      if (!response?.access_token || !response?.user) {
        return {
          success: false,
          error: 'The authentication server returned an invalid response.',
        };
      }

      localStorage.setItem('token', response.access_token);
      localStorage.removeItem('access_token');

      const authenticatedUser = normalizeUser(response.user);
      setUser(authenticatedUser);

      return { success: true, user: authenticatedUser };
    } catch (error) {
      return {
        success: false,
        error: error.message || 'Unable to sign in.',
      };
    }
  }, []);

  // Public self-registration is disabled until secure staff provisioning
  // is implemented and enforced by the backend.
  const signup = useCallback(() => ({
    success: false,
    error: 'Public registration is disabled. Please contact your system administrator.',
  }), []);

  const logout = useCallback(() => {
    clearSession();
    setUser(null);
  }, []);

  // No backend profile-update endpoint has been established.
  // Never pretend that local edits update the authoritative account.
  const updateProfile = useCallback(() => ({
    success: false,
    error: 'Profile changes are currently restricted. Contact your system administrator.',
  }), []);

  // Local-only demo authentication is deliberately disabled.
  const quickDemoLogin = useCallback(() => ({
    success: false,
    error: 'Demo login is disabled. Sign in using a backend account.',
  }), []);

  return (
    <AuthContext.Provider
      value={{
        user,
        isAuthenticated: !!user,
        loading,
        login,
        signup,
        logout,
        updateProfile,
        quickDemoLogin,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  const context = useContext(AuthContext);

  if (!context) {
    throw new Error('useAuth must be used within an AuthProvider');
  }

  return context;
}
