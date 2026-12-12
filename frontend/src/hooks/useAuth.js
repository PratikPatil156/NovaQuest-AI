import { useState, useEffect, useCallback } from 'react';
import { apiUrl } from '../services/apiClient';

const TOKEN_STORAGE_KEY = 'novaquest_auth_token';
const USER_STORAGE_KEY = 'novaquest_auth_user';

export function useAuth() {
  const [token, setToken] = useState(() => localStorage.getItem(TOKEN_STORAGE_KEY) || '');
  const [user, setUser] = useState(() => {
    try {
      const saved = localStorage.getItem(USER_STORAGE_KEY);
      return saved ? JSON.parse(saved) : null;
    } catch {
      return null;
    }
  });
  const [isCheckingAuth, setIsCheckingAuth] = useState(() =>
    Boolean(localStorage.getItem(TOKEN_STORAGE_KEY))
  );

  const logout = useCallback(() => {
    localStorage.removeItem(TOKEN_STORAGE_KEY);
    localStorage.removeItem(USER_STORAGE_KEY);
    setToken('');
    setUser(null);
  }, []);

  const handleAuthSuccess = useCallback((accessToken, authUser) => {
    localStorage.setItem(TOKEN_STORAGE_KEY, accessToken);
    localStorage.setItem(USER_STORAGE_KEY, JSON.stringify(authUser));
    setToken(accessToken);
    setUser(authUser);
    setIsCheckingAuth(false);
  }, []);

  const authFetch = useCallback(async (url, options = {}) => {
    const headers = new Headers(options.headers || {});
    if (token) {
      headers.set('Authorization', `Bearer ${token}`);
    }
    const response = await fetch(apiUrl(url), { ...options, headers });
    if (response.status === 401) {
      logout();
    }
    return response;
  }, [token, logout]);

  useEffect(() => {
    let isMounted = true;
    if (!token) {
      return undefined;
    }

    const verifySession = async () => {
      try {
        const response = await fetch(apiUrl('/api/auth/me'), {
          headers: { Authorization: `Bearer ${token}` },
        });
        if (!isMounted) return;
        if (response.ok) {
          const data = await response.json();
          if (isMounted && data.user) {
            setUser(data.user);
            localStorage.setItem(USER_STORAGE_KEY, JSON.stringify(data.user));
          }
        } else if (response.status === 401) {
          logout();
        }
      } catch (error) {
        console.error('Session verification error:', error);
      } finally {
        if (isMounted) {
          setIsCheckingAuth(false);
        }
      }
    };

    verifySession();
    return () => {
      isMounted = false;
    };
  }, [token, logout]);

  return { token, user, isCheckingAuth, handleAuthSuccess, logout, authFetch };
}
