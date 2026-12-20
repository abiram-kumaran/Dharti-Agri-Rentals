import React, {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useState,
} from 'react'
import type { User, AuthResponse, LoginRequest } from './api-types'
import {
  ACCESS_TOKEN_KEY,
  ACCOUNT_RESTRICTED_EVENT,
  AUTH_EXPIRED_EVENT,
  REFRESH_TOKEN_KEY,
  USER_KEY,
  authenticatedFetch,
  clearAuthStorage,
  getAccessToken,
  getRefreshToken,
  normalizeApiError,
  refreshAccessToken,
} from './api-client'

interface AuthContextType {
  user: User | null
  isAuthenticated: boolean
  isInitializing: boolean
  /** Kept as alias for backwards compatibility */
  isLoading: boolean
  sessionExpired: boolean
  clearSessionExpired: () => void
  login: (credentials: LoginRequest) => Promise<User>
  logout: () => void
}

const AuthContext = createContext<AuthContextType | undefined>(undefined)

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<User | null>(null)
  const [isInitializing, setIsInitializing] = useState(true)
  const [sessionExpired, setSessionExpired] = useState(false)

  const handleExpired = useCallback(() => {
    clearAuthStorage()
    setUser(null)
    setSessionExpired(true)
  }, [])

  // Validate stored token on app boot via /api/v1/auth/me (refreshing once if needed).
  useEffect(() => {
    let active = true
    async function verifySession() {
      const access = getAccessToken()
      const refresh = getRefreshToken()
      if (!access && !refresh) {
        if (active) setIsInitializing(false)
        return
      }
      try {
        if (!access && refresh) {
          const refreshed = await refreshAccessToken()
          if (!refreshed) {
            if (active) handleExpired()
            return
          }
        }
        const resp = await authenticatedFetch('/api/v1/auth/me')
        if (!resp.ok) {
          if (active) handleExpired()
          return
        }
        const me = (await resp.json()) as User
        localStorage.setItem(USER_KEY, JSON.stringify(me))
        if (active) {
          setUser(me)
          setSessionExpired(false)
        }
      } catch {
        // Network error / server restart: keep cached user if present so transient blips don't wipe login
        const saved = localStorage.getItem(USER_KEY)
        if (saved && active) {
          try {
            setUser(JSON.parse(saved) as User)
          } catch {
            clearAuthStorage()
          }
        }
      } finally {
        if (active) setIsInitializing(false)
      }
    }
    void verifySession()
    return () => {
      active = false
    }
  }, [handleExpired])

  // Listen for auth-expired events, live restriction updates, focus refresh, and cross-tab logout
  const refreshMe = useCallback(async () => {
    if (!getAccessToken() && !getRefreshToken()) return
    try {
      const resp = await authenticatedFetch('/api/v1/auth/me')
      if (!resp.ok) return
      const me = (await resp.json()) as User
      localStorage.setItem(USER_KEY, JSON.stringify(me))
      setUser((prev) => {
        if (
          prev &&
          prev.id === me.id &&
          prev.role === me.role &&
          prev.employment_status === me.employment_status &&
          prev.status_reason === me.status_reason &&
          prev.name === me.name
        ) {
          return prev
        }
        return me
      })
    } catch {
      // Ignore transient network errors during background sync
    }
  }, [])

  useEffect(() => {
    const onExpired = () => handleExpired()
    const onRestricted = () => void refreshMe()
    const onFocus = () => void refreshMe()
    const onStorage = (e: StorageEvent) => {
      if (e.key === ACCESS_TOKEN_KEY && !e.newValue) {
        setUser(null)
      }
    }
    window.addEventListener(AUTH_EXPIRED_EVENT, onExpired)
    window.addEventListener(ACCOUNT_RESTRICTED_EVENT, onRestricted)
    window.addEventListener('focus', onFocus)
    window.addEventListener('storage', onStorage)
    const timer = window.setInterval(() => void refreshMe(), 15_000)
    return () => {
      window.removeEventListener(AUTH_EXPIRED_EVENT, onExpired)
      window.removeEventListener(ACCOUNT_RESTRICTED_EVENT, onRestricted)
      window.removeEventListener('focus', onFocus)
      window.removeEventListener('storage', onStorage)
      window.clearInterval(timer)
    }
  }, [handleExpired, refreshMe])

  const login = async (credentials: LoginRequest): Promise<User> => {
    const payload = {
      phone: credentials.phone.trim(),
      password: credentials.password,
    }
    let response: Response
    try {
      response = await fetch('/api/v1/auth/login', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      })
    } catch {
      throw {
        error: {
          code: 'BUSINESS_RULE',
          message:
            'Cannot reach the server. Please make sure the backend is running.',
        },
      }
    }

    const body = await response.json().catch(() => null)
    if (!response.ok) {
      throw normalizeApiError(response.status, body)
    }

    const data = body as AuthResponse
    localStorage.setItem(ACCESS_TOKEN_KEY, data.access)
    localStorage.setItem(REFRESH_TOKEN_KEY, data.refresh)
    localStorage.setItem(USER_KEY, JSON.stringify(data.user))
    setSessionExpired(false)
    setUser(data.user)
    return data.user
  }

  const logout = () => {
    clearAuthStorage()
    setSessionExpired(false)
    setUser(null)
  }

  return (
    <AuthContext.Provider
      value={{
        user,
        isAuthenticated: !!user,
        isInitializing,
        isLoading: isInitializing,
        sessionExpired,
        clearSessionExpired: () => setSessionExpired(false),
        login,
        logout,
      }}
    >
      {children}
    </AuthContext.Provider>
  )
}

export function useAuth() {
  const context = useContext(AuthContext)
  if (context === undefined) {
    throw new Error('useAuth must be used within AuthProvider')
  }
  return context
}
