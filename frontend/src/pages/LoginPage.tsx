import { useState } from 'react'
import type { FormEvent } from 'react'
import {
  AlertCircle,
  ArrowRight,
  CheckCircle2,
  Eye,
  EyeOff,
  Loader2,
  LogIn,
  LogOut,
} from 'lucide-react'
import { Link, useLocation, useNavigate, useSearchParams } from 'react-router-dom'
import AuthLayout from '../components/auth/AuthLayout.tsx'
import {
  ACTIVE_SESSION_ERROR_MESSAGE,
  getHomeRouteForRole,
  useAuth,
} from '../context/AuthContext.tsx'
import { ApiError } from '../lib/api.ts'
import { normalizeIndianPhoneClient } from '../types/invitation.ts'

interface LoginLocationState {
  from?: string
  registeredEmail?: string
  registrationSuccess?: boolean
}

const EMAIL_PATTERN = /^[^\s@]+@[^\s@]+\.[^\s@]+$/

export default function LoginPage() {
  const { login, logout, user, isAuthenticated, isLoading } = useAuth()
  const navigate = useNavigate()
  const location = useLocation()
  const [searchParams] = useSearchParams()

  const locationState = (location.state as LoginLocationState | null) ?? null
  const roleHint = searchParams.get('role')?.toLowerCase()
  const isTenantHint = roleHint === 'tenant'
  const isOwnerHint = roleHint === 'owner'

  const [loginMethod, setLoginMethod] = useState<'email' | 'phone'>('email')
  const [email, setEmail] = useState(locationState?.registeredEmail ?? '')
  const [phoneNumber, setPhoneNumber] = useState('')
  const [password, setPassword] = useState('')
  const [showPassword, setShowPassword] = useState(false)
  const [isSubmitting, setIsSubmitting] = useState(false)
  const [errorMessage, setErrorMessage] = useState<string | null>(null)
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({})

  const badgeText = isTenantHint
    ? 'Tenant Sign In'
    : isOwnerHint
      ? 'Owner Sign In'
      : 'Account Sign In'

  const subtitle = isTenantHint
    ? 'Sign in with your assigned resident email or verified phone number.'
    : isOwnerHint
      ? 'Sign in to access your PropMind AI owner account.'
      : 'Sign in with your PropMind AI account credentials.'

  function validate(): boolean {
    const errors: Record<string, string> = {}

    if (loginMethod === 'email') {
      const trimmedEmail = email.trim()
      if (!trimmedEmail) {
        errors.email = 'Email address is required.'
      } else if (!EMAIL_PATTERN.test(trimmedEmail)) {
        errors.email = 'Enter a valid email address.'
      }
    } else {
      if (!normalizeIndianPhoneClient(phoneNumber)) {
        errors.phone_number =
          'Enter a valid 10-digit Indian mobile number (e.g., 9876543210).'
      }
    }

    if (!password) {
      errors.password = 'Password is required.'
    }

    setFieldErrors(errors)
    return Object.keys(errors).length === 0
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setErrorMessage(null)

    if (!validate()) {
      return
    }

    setIsSubmitting(true)
    try {
      const payload =
        loginMethod === 'email'
          ? { email: email.trim().toLowerCase(), password }
          : {
              phone_number: normalizeIndianPhoneClient(phoneNumber)!,
              password,
            }
      const authenticatedUser = await login(payload)

      const roleHome = getHomeRouteForRole(authenticatedUser.role)
      const requestedFrom = locationState?.from
      const isCompatibleFrom =
        requestedFrom &&
        ((authenticatedUser.role === 'OWNER' && requestedFrom.startsWith('/owner')) ||
          (authenticatedUser.role === 'TENANT' && requestedFrom.startsWith('/tenant')))

      navigate(isCompatibleFrom ? requestedFrom : roleHome, { replace: true })
    } catch (error) {
      if (error instanceof ApiError) {
        setErrorMessage(error.message)
        if (error.fieldErrors) {
          setFieldErrors(error.fieldErrors)
        }
      } else if (error instanceof Error && error.message === ACTIVE_SESSION_ERROR_MESSAGE) {
        setErrorMessage(ACTIVE_SESSION_ERROR_MESSAGE)
      } else {
        setErrorMessage('Unable to sign in right now. Please try again.')
      }
    } finally {
      setIsSubmitting(false)
    }
  }

  if (!isLoading && isAuthenticated && user) {
    const currentHome = getHomeRouteForRole(user.role)
    return (
      <AuthLayout
        badge="Active Session"
        title="Already signed in"
        subtitle={`You are currently signed in as ${user.full_name} (${user.role}).`}
        backTo={currentHome}
        backLabel="Back to dashboard"
      >
        <div className="space-y-5 rounded-2xl border border-slate-200/90 bg-white p-6 shadow-sm sm:p-8">
          <div
            role="alert"
            className="flex items-start gap-2.5 rounded-xl border border-amber-200 bg-amber-50 p-3.5 text-sm text-amber-900"
          >
            <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-amber-600" />
            <span>{ACTIVE_SESSION_ERROR_MESSAGE}</span>
          </div>

          <div className="rounded-xl border border-slate-200 bg-slate-50/70 p-4 text-sm">
            <p className="font-semibold text-navy-900">{user.full_name}</p>
            <p className="mt-0.5 text-xs text-slate-600">
              {user.email || user.phone_number || 'Active account'} · Role:{' '}
              <span className="font-semibold text-navy-900">{user.role}</span>
            </p>
          </div>

          <div className="flex flex-col gap-2.5 sm:flex-row">
            <button
              type="button"
              onClick={() => navigate(currentHome, { replace: true })}
              className="inline-flex flex-1 items-center justify-center gap-2 rounded-xl bg-navy-900 px-4 py-2.5 text-sm font-semibold text-white hover:bg-navy-800"
            >
              Go to Dashboard
              <ArrowRight className="h-4 w-4" />
            </button>
            <button
              type="button"
              onClick={() => {
                logout()
                setErrorMessage(null)
                setFieldErrors({})
                setPassword('')
              }}
              className="inline-flex flex-1 items-center justify-center gap-2 rounded-xl border border-red-200 bg-red-50 px-4 py-2.5 text-sm font-semibold text-red-700 hover:bg-red-100"
            >
              <LogOut className="h-4 w-4" />
              Sign Out
            </button>
          </div>
        </div>
      </AuthLayout>
    )
  }

  return (
    <AuthLayout
      badge={badgeText}
      title="Welcome back"
      subtitle={subtitle}
      backTo="/get-started"
      backLabel="Change role"
    >
      <div className="rounded-2xl border border-slate-200/90 bg-white p-6 shadow-sm sm:p-8">
        {locationState?.registrationSuccess && (
          <div
            role="status"
            className="mb-5 flex items-start gap-2.5 rounded-xl border border-emerald-200 bg-emerald-50 p-3.5 text-sm text-emerald-800"
          >
            <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-emerald-600" />
            <span>Owner account created. Sign in with your new credentials.</span>
          </div>
        )}

        {errorMessage && (
          <div
            role="alert"
            className="mb-5 flex items-start gap-2.5 rounded-xl border border-red-200 bg-red-50 p-3.5 text-sm text-red-700"
          >
            <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-red-600" />
            <span>{errorMessage}</span>
          </div>
        )}

        <form onSubmit={handleSubmit} noValidate className="space-y-5">
          {/* Email / Phone toggle (phone login supports invited tenants) */}
          {!isOwnerHint && (
            <div
              role="tablist"
              aria-label="Sign-in method"
              className="grid grid-cols-2 gap-1.5 rounded-xl bg-slate-100 p-1"
            >
              <button
                type="button"
                role="tab"
                aria-selected={loginMethod === 'email'}
                onClick={() => {
                  setLoginMethod('email')
                  setErrorMessage(null)
                  setFieldErrors({})
                }}
                className={`rounded-lg px-3 py-2 text-xs font-semibold transition-all ${
                  loginMethod === 'email'
                    ? 'bg-white text-navy-900 shadow-xs'
                    : 'text-slate-600 hover:text-navy-900'
                }`}
              >
                Email Address
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={loginMethod === 'phone'}
                onClick={() => {
                  setLoginMethod('phone')
                  setErrorMessage(null)
                  setFieldErrors({})
                }}
                className={`rounded-lg px-3 py-2 text-xs font-semibold transition-all ${
                  loginMethod === 'phone'
                    ? 'bg-white text-navy-900 shadow-xs'
                    : 'text-slate-600 hover:text-navy-900'
                }`}
              >
                Phone Number
              </button>
            </div>
          )}

          {loginMethod === 'email' ? (
            <div>
              <label
                htmlFor="login-email"
                className="mb-1.5 block text-sm font-medium text-navy-900"
              >
                Email address
              </label>
              <input
                id="login-email"
                name="email"
                type="email"
                autoComplete="email"
                value={email}
                onChange={(event) => {
                  setEmail(event.target.value)
                  if (fieldErrors.email) {
                    setFieldErrors((prev) => ({ ...prev, email: '' }))
                  }
                }}
                placeholder="name@example.com"
                className={`w-full rounded-xl border bg-slate-50/50 px-3.5 py-2.5 text-sm text-slate-900 placeholder:text-slate-400 transition-colors focus:bg-white focus:outline-none focus:ring-2 ${
                  fieldErrors.email
                    ? 'border-red-300 focus:border-red-500 focus:ring-red-500/20'
                    : 'border-slate-300 focus:border-blue-600 focus:ring-blue-600/20'
                }`}
              />
              {fieldErrors.email && (
                <p className="mt-1.5 text-xs font-medium text-red-600">
                  {fieldErrors.email}
                </p>
              )}
            </div>
          ) : (
            <div>
              <label
                htmlFor="login-phone"
                className="mb-1.5 block text-sm font-medium text-navy-900"
              >
                Verified Indian mobile number
              </label>
              <input
                id="login-phone"
                name="phone_number"
                type="tel"
                autoComplete="tel"
                value={phoneNumber}
                onChange={(event) => {
                  setPhoneNumber(event.target.value)
                  if (fieldErrors.phone_number) {
                    setFieldErrors((prev) => ({ ...prev, phone_number: '' }))
                  }
                }}
                placeholder="+91 98765 43210"
                className={`w-full rounded-xl border bg-slate-50/50 px-3.5 py-2.5 text-sm text-slate-900 placeholder:text-slate-400 transition-colors focus:bg-white focus:outline-none focus:ring-2 ${
                  fieldErrors.phone_number
                    ? 'border-red-300 focus:border-red-500 focus:ring-red-500/20'
                    : 'border-slate-300 focus:border-blue-600 focus:ring-blue-600/20'
                }`}
              />
              {fieldErrors.phone_number && (
                <p className="mt-1.5 text-xs font-medium text-red-600">
                  {fieldErrors.phone_number}
                </p>
              )}
            </div>
          )}

          <div>
            <label
              htmlFor="login-password"
              className="mb-1.5 block text-sm font-medium text-navy-900"
            >
              Password
            </label>
            <div className="relative">
              <input
                id="login-password"
                name="password"
                type={showPassword ? 'text' : 'password'}
                autoComplete="current-password"
                value={password}
                onChange={(event) => {
                  setPassword(event.target.value)
                  if (fieldErrors.password) {
                    setFieldErrors((prev) => ({ ...prev, password: '' }))
                  }
                }}
                placeholder="Enter your password"
                className={`w-full rounded-xl border bg-slate-50/50 py-2.5 pl-3.5 pr-11 text-sm text-slate-900 placeholder:text-slate-400 transition-colors focus:bg-white focus:outline-none focus:ring-2 ${
                  fieldErrors.password
                    ? 'border-red-300 focus:border-red-500 focus:ring-red-500/20'
                    : 'border-slate-300 focus:border-blue-600 focus:ring-blue-600/20'
                }`}
              />
              <button
                type="button"
                onClick={() => setShowPassword((visible) => !visible)}
                className="absolute right-2.5 top-1/2 -translate-y-1/2 rounded-lg p-1.5 text-slate-500 transition-colors hover:bg-slate-100 hover:text-navy-900"
                aria-label={showPassword ? 'Hide password' : 'Show password'}
              >
                {showPassword ? (
                  <EyeOff className="h-4 w-4" />
                ) : (
                  <Eye className="h-4 w-4" />
                )}
              </button>
            </div>
            {fieldErrors.password && (
              <p className="mt-1.5 text-xs font-medium text-red-600">
                {fieldErrors.password}
              </p>
            )}
          </div>

          <button
            type="submit"
            disabled={isSubmitting}
            className="inline-flex w-full items-center justify-center gap-2 rounded-xl bg-navy-900 px-5 py-3 text-sm font-semibold text-white shadow-sm transition-colors hover:bg-navy-800 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-blue-600 disabled:cursor-not-allowed disabled:opacity-65"
          >
            {isSubmitting ? (
              <>
                <Loader2 className="h-4 w-4 animate-spin" />
                Signing in…
              </>
            ) : (
              <>
                <LogIn className="h-4 w-4" />
                Sign In
              </>
            )}
          </button>
        </form>

        <div className="mt-6 border-t border-slate-100 pt-5 text-center text-sm text-slate-600">
          {isTenantHint ? (
            <p className="text-xs leading-relaxed text-slate-500">
              Tenant accounts are created through property invitations. Need an
              owner account instead?{' '}
              <Link
                to="/register/owner"
                className="font-semibold text-blue-600 hover:text-blue-700"
              >
                Register as Owner
              </Link>
            </p>
          ) : (
            <p>
              New property owner?{' '}
              <Link
                to="/register/owner"
                className="font-semibold text-blue-600 hover:text-blue-700"
              >
                Create an owner account
              </Link>
            </p>
          )}
        </div>
      </div>
    </AuthLayout>
  )
}
