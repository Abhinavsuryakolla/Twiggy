import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
} from 'react'
import * as api from '../lib/api'

const AuthContext = createContext(null)

export function AuthProvider({ children }) {
  const [token, setToken] = useState(() => api.getStoredToken())
  const [user, setUser] = useState(null)
  const [initializing, setInitializing] = useState(() => Boolean(api.getStoredToken()))

  const logout = useCallback(() => {
    api.setStoredToken(null)
    setToken(null)
    setUser(null)
  }, [])

  const refreshProfile = useCallback(
    async (tokenOverride) => {
      const activeToken = tokenOverride ?? api.getStoredToken()
      if (!activeToken) {
        setUser(null)
        return null
      }

      try {
        const profile = await api.getProfile(activeToken)
        setUser(profile)
        return profile
      } catch (err) {
        if (err?.status === 401 || err?.error_code === 'UNAUTHORIZED') {
          logout()
          return null
        }
        throw err
      }
    },
    [logout],
  )

  useEffect(() => {
    let cancelled = false

    async function validateInitialSession() {
      const stored = api.getStoredToken()
      if (!stored) {
        if (!cancelled) setInitializing(false)
        return
      }
      try {
        const profile = await api.getProfile(stored)
        if (!cancelled) {
          setToken(stored)
          setUser(profile)
        }
      } catch (err) {
        if (!cancelled && (err?.status === 401 || err?.error_code === 'UNAUTHORIZED')) {
          api.setStoredToken(null)
          setToken(null)
          setUser(null)
        }
      } finally {
        if (!cancelled) setInitializing(false)
      }
    }

    validateInitialSession()
    return () => {
      cancelled = true
    }
  }, [])

  const login = useCallback(async (credentials) => {
    const res = await api.login(credentials)
    api.setStoredToken(res.token)
    setToken(res.token)
    setUser(res.user)
    return res.user
  }, [])

  const signup = useCallback(async (payload) => {
    const res = await api.signup(payload)
    api.setStoredToken(res.token)
    setToken(res.token)
    setUser(res.user)
    return res.user
  }, [])

  const quickDemoLogin = useCallback(async (demoPayload) => {
    const { token: evalToken } = await api.createEvalToken(
      demoPayload || {
        diet: 'veg',
        allergens: ['peanut'],
        city: 'Bengaluru',
        budget: 500,
      },
    )
    api.setStoredToken(evalToken)
    setToken(evalToken)
    const profile = await api.getProfile(evalToken)
    setUser(profile)
    return profile
  }, [])

  const updateUserProfile = useCallback(async (payload) => {
    const updated = await api.updateProfile(payload)
    setUser(updated)
    return updated
  }, [])

  const value = useMemo(
    () => ({
      token,
      user,
      initializing,
      isAuthenticated: Boolean(token && user),
      login,
      signup,
      logout,
      refreshProfile,
      quickDemoLogin,
      updateUserProfile,
    }),
    [
      token,
      user,
      initializing,
      login,
      signup,
      logout,
      refreshProfile,
      quickDemoLogin,
      updateUserProfile,
    ],
  )

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}

export function useAuth() {
  const ctx = useContext(AuthContext)
  if (!ctx) {
    throw new Error('useAuth must be used inside an AuthProvider.')
  }
  return ctx
}
