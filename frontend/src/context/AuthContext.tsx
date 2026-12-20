import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
} from 'react'
import type { ReactNode } from 'react'
import { authApi } from '../lib/api.ts'
import {
  clearStoredToken,
  getStoredToken,
  setStoredToken,
} from '../lib/tokenStorage.ts'
import type {
  LoginPayload,
  RegisterOwnerPayload,
  User,
  UserRole,
} from '../types/auth.ts'

export const ACTIVE_SESSION_ERROR_MESSAGE =
  'Please sign out of your current account before signing in with another account.'

export function getHomeRouteForRole(role: UserRole): string {
  return role === 'OWNER' ? '/owner/home' : '/tenant/home'
}

interface AuthContextValue {
  user: User | null
  token: string | null
  isAuthenticated: boolean
  isLoading: boolean
  login: (payload: LoginPayload) => Promise<User>
  loginWithToken: (accessToken: string) => Promise<User>
  registerOwner: (payload: Omit<RegisterOwnerPayload, 'role'>) => Promise<User>
  logout: () => void
  refreshUser: () => Promise<User | null>
}

const AuthContext = createContext<AuthContextValue | null>(null)

export function AuthProvider({ children }: { children: ReactNode }) {
  const [token, setToken] = useState<string | null>(() => getStoredToken())
  const [user, setUser] = useState<User | null>(null)
  const [isLoading, setIsLoading] = useState<boolean>(() => Boolean(getStoredToken()))

  const clearSession = useCallback(() => {
    clearStoredToken()
    setToken(null)
    setUser(null)
  }, [])

  const fetchCurrentUser = useCallback(
    async (activeToken: string): Promise<User> => {
      const profile = await authApi.getMe(activeToken)
      setUser(profile)
      return profile
    },
    [],
  )

  // Restore session from sessionStorage on initial load using GET /api/auth/me
  useEffect(() => {
    let cancelled = false
    const stored = getStoredToken()

    if (!stored) {
      setIsLoading(false)
      return () => {
        cancelled = true
      }
    }

    setIsLoading(true)
    authApi
      .getMe(stored)
      .then((profile) => {
        if (!cancelled) {
          setToken(stored)
          setUser(profile)
        }
      })
      .catch(() => {
        if (!cancelled) {
          clearSession()
        }
      })
      .finally(() => {
        if (!cancelled) {
          setIsLoading(false)
        }
      })

    return () => {
      cancelled = true
    }
  }, [clearSession])

  const loginWithToken = useCallback(
    async (accessToken: string): Promise<User> => {
      setStoredToken(accessToken)
      setToken(accessToken)
      try {
        return await fetchCurrentUser(accessToken)
      } catch (err) {
        clearSession()
        throw err
      }
    },
    [clearSession, fetchCurrentUser],
  )

  const login = useCallback(
    async (payload: LoginPayload): Promise<User> => {
      if (getStoredToken() || (user && token)) {
        throw new Error(ACTIVE_SESSION_ERROR_MESSAGE)
      }
      const response = await authApi.login(payload)
      return loginWithToken(response.access_token)
    },
    [loginWithToken, token, user],
  )

  const registerOwner = useCallback(
    async (payload: Omit<RegisterOwnerPayload, 'role'>): Promise<User> => {
      return authApi.registerOwner({
        ...payload,
        role: 'OWNER',
      })
    },
    [],
  )

  const logout = useCallback(() => {
    clearSession()
  }, [clearSession])

  const refreshUser = useCallback(async (): Promise<User | null> => {
    const activeToken = token || getStoredToken()
    if (!activeToken) {
      clearSession()
      return null
    }
    try {
      return await fetchCurrentUser(activeToken)
    } catch {
      clearSession()
      return null
    }
  }, [clearSession, fetchCurrentUser, token])

  const value = useMemo<AuthContextValue>(
    () => ({
      user,
      token,
      isAuthenticated: Boolean(user && token),
      isLoading,
      login,
      loginWithToken,
      registerOwner,
      logout,
      refreshUser,
    }),
    [user, token, isLoading, login, loginWithToken, registerOwner, logout, refreshUser],
  )

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext)
  if (!ctx) {
    throw new Error('useAuth must be used within an AuthProvider.')
  }
  return ctx
}
