import { useState } from 'react'
import {
  AlertCircle,
  ArrowRight,
  Check,
  Loader2,
  ShieldCheck,
  Sparkles,
  UtensilsCrossed,
  Zap,
} from 'lucide-react'
import { useAuth } from '../context/AuthContext'
import {
  ALLERGEN_OPTIONS,
  CITIES,
  DEMO_PROFILES,
  DIET_OPTIONS,
} from '../lib/constants'

export default function AuthScreen() {
  const { login, signup, quickDemoLogin } = useAuth()
  const [mode, setMode] = useState('login')
  const [submitting, setSubmitting] = useState(false)
  const [demoLoadingId, setDemoLoadingId] = useState(null)
  const [error, setError] = useState('')

  // Login fields
  const [loginEmail, setLoginEmail] = useState('')
  const [loginPassword, setLoginPassword] = useState('')

  // Signup fields
  const [name, setName] = useState('')
  const [signupEmail, setSignupEmail] = useState('')
  const [signupPassword, setSignupPassword] = useState('')
  const [city, setCity] = useState('Bengaluru')
  const [address, setAddress] = useState('')
  const [diet, setDiet] = useState('veg')
  const [allergens, setAllergens] = useState(['peanut'])
  const [budget, setBudget] = useState('500')

  const toggleAllergen = (value) => {
    setAllergens((prev) =>
      prev.includes(value)
        ? prev.filter((item) => item !== value)
        : [...prev, value],
    )
  }

  const handleLoginSubmit = async (e) => {
    e.preventDefault()
    setError('')
    setSubmitting(true)
    try {
      await login({
        email: loginEmail.trim(),
        password: loginPassword,
      })
    } catch (err) {
      setError(err?.message || 'Unable to sign in. Please check your credentials.')
    } finally {
      setSubmitting(false)
    }
  }

  const handleSignupSubmit = async (e) => {
    e.preventDefault()
    setError('')
    const numericBudget = Number(budget)
    if (!Number.isFinite(numericBudget) || numericBudget <= 0) {
      setError('Please enter a valid positive default budget in ₹.')
      return
    }
    setSubmitting(true)
    try {
      await signup({
        name: name.trim(),
        email: signupEmail.trim(),
        password: signupPassword,
        city,
        address: address.trim(),
        diet,
        allergens,
        budget: numericBudget,
      })
    } catch (err) {
      setError(err?.message || 'Unable to create account.')
    } finally {
      setSubmitting(false)
    }
  }

  const handleDemoClick = async (preset) => {
    setError('')
    setDemoLoadingId(preset.id)
    try {
      await quickDemoLogin(preset.payload)
    } catch (err) {
      setError(
        err?.message ||
          'Instant demo login failed. Make sure the Twiggy backend is running.',
      )
    } finally {
      setDemoLoadingId(null)
    }
  }

  const isBusy = submitting || Boolean(demoLoadingId)

  return (
    <div className="min-h-screen bg-gradient-to-br from-orange-50 via-stone-50 to-amber-50/70 px-4 py-8 sm:px-6 lg:px-8">
      <div className="mx-auto grid max-w-6xl items-start gap-8 lg:grid-cols-12 lg:gap-10">
        {/* Left Brand & Guardrail Overview */}
        <div className="space-y-6 pt-2 lg:col-span-5 lg:pt-8">
          <div className="inline-flex items-center gap-2.5 rounded-full border border-orange-200/80 bg-white/90 px-3.5 py-1.5 shadow-xs">
            <span className="flex h-7 w-7 items-center justify-center rounded-full bg-gradient-to-br from-orange-500 to-amber-500 text-white">
              <Sparkles className="h-4 w-4" />
            </span>
            <span className="text-xs font-semibold tracking-wide text-orange-700 uppercase">
              Twiggy Genie · MCP + LangGraph
            </span>
          </div>

          <div className="space-y-3">
            <h1 className="text-3xl font-bold tracking-tight text-slate-900 sm:text-4xl">
              Order smarter with{' '}
              <span className="bg-gradient-to-r from-orange-600 to-amber-500 bg-clip-text text-transparent">
                guardrailed AI
              </span>
            </h1>
            <p className="text-base leading-relaxed text-slate-600">
              Tell Genie what you&apos;re craving. Every search, menu check, and
              cart update strictly honors your dietary rules, allergen blocks,
              and two-step order confirmation.
            </p>
          </div>

          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-1">
            <div className="flex items-start gap-3 rounded-2xl border border-slate-200/80 bg-white/85 p-4 shadow-xs">
              <div className="rounded-xl bg-emerald-50 p-2 text-emerald-600">
                <ShieldCheck className="h-5 w-5" />
              </div>
              <div>
                <h3 className="text-sm font-semibold text-slate-900">
                  Deterministic Diet &amp; Allergen Guardrails
                </h3>
                <p className="mt-0.5 text-xs leading-relaxed text-slate-600">
                  Jain, Veg, Eggetarian, and allergen exclusions are enforced in
                  server-side Python and MCP tools before anything hits your cart.
                </p>
              </div>
            </div>

            <div className="flex items-start gap-3 rounded-2xl border border-slate-200/80 bg-white/85 p-4 shadow-xs">
              <div className="rounded-xl bg-orange-50 p-2 text-orange-600">
                <UtensilsCrossed className="h-5 w-5" />
              </div>
              <div>
                <h3 className="text-sm font-semibold text-slate-900">
                  Two-Step Order Confirmation &amp; Live Tracking
                </h3>
                <p className="mt-0.5 text-xs leading-relaxed text-slate-600">
                  Genie always shows an itemized preview first and streams
                  real-time delivery stages once confirmed.
                </p>
              </div>
            </div>
          </div>
        </div>

        {/* Right Auth Card */}
        <div className="lg:col-span-7">
          <div className="overflow-hidden rounded-3xl border border-slate-200/90 bg-white shadow-xl shadow-orange-950/5">
            {/* Instant Demo Banner */}
            <div className="border-b border-orange-100 bg-gradient-to-r from-orange-50 via-amber-50/80 to-orange-50 p-5 sm:p-6">
              <div className="flex items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <Zap className="h-4 w-4 text-orange-600" />
                  <h2 className="text-sm font-semibold text-slate-900">
                    Try Instant Demo Profile
                  </h2>
                </div>
                <span className="rounded-full bg-white px-2.5 py-0.5 text-[11px] font-medium text-orange-700 ring-1 ring-orange-200">
                  1-Click Incognito Access
                </span>
              </div>
              <p className="mt-1 text-xs text-slate-600">
                Jump straight into Genie with a pre-configured dietary profile
                via <code className="rounded bg-white/80 px-1 py-0.5 text-[11px] text-slate-700">/api/eval/token</code>.
              </p>

              <div className="mt-3.5 grid gap-2.5 sm:grid-cols-3">
                {DEMO_PROFILES.map((preset) => {
                  const loadingThis = demoLoadingId === preset.id
                  return (
                    <button
                      key={preset.id}
                      type="button"
                      disabled={isBusy}
                      onClick={() => handleDemoClick(preset)}
                      className="group flex flex-col items-start justify-between rounded-2xl border border-orange-200/90 bg-white p-3 text-left transition hover:border-orange-400 hover:bg-orange-50/40 disabled:cursor-not-allowed disabled:opacity-60"
                    >
                      <div className="flex w-full items-center justify-between gap-1">
                        <span className="rounded-md bg-orange-100 px-1.5 py-0.5 text-[10px] font-semibold text-orange-800 uppercase">
                          {preset.badge}
                        </span>
                        {loadingThis ? (
                          <Loader2 className="h-3.5 w-3.5 animate-spin text-orange-600" />
                        ) : (
                          <ArrowRight className="h-3.5 w-3.5 text-slate-400 transition group-hover:translate-x-0.5 group-hover:text-orange-600" />
                        )}
                      </div>
                      <span className="mt-2 text-xs font-semibold text-slate-900">
                        {preset.title}
                      </span>
                      <span className="mt-0.5 text-[11px] text-slate-500">
                        {preset.subtitle}
                      </span>
                    </button>
                  )
                })}
              </div>
            </div>

            {/* Login / Sign Up Tabs */}
            <div className="p-5 sm:p-7">
              <div className="mb-6 grid grid-cols-2 rounded-xl bg-slate-100 p-1">
                <button
                  type="button"
                  onClick={() => {
                    setMode('login')
                    setError('')
                  }}
                  className={`rounded-lg py-2 text-sm font-semibold transition ${
                    mode === 'login'
                      ? 'bg-white text-slate-900 shadow-xs'
                      : 'text-slate-600 hover:text-slate-900'
                  }`}
                >
                  Sign In
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setMode('signup')
                    setError('')
                  }}
                  className={`rounded-lg py-2 text-sm font-semibold transition ${
                    mode === 'signup'
                      ? 'bg-white text-slate-900 shadow-xs'
                      : 'text-slate-600 hover:text-slate-900'
                  }`}
                >
                  Create Account
                </button>
              </div>

              {error && (
                <div className="mb-5 flex items-start gap-2.5 rounded-xl border border-rose-200 bg-rose-50 px-3.5 py-2.5 text-xs text-rose-800">
                  <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-rose-600" />
                  <span>{error}</span>
                </div>
              )}

              {mode === 'login' ? (
                <form onSubmit={handleLoginSubmit} className="space-y-4">
                  <div>
                    <label
                      htmlFor="login-email"
                      className="block text-xs font-semibold text-slate-700"
                    >
                      Email address
                    </label>
                    <input
                      id="login-email"
                      type="email"
                      required
                      value={loginEmail}
                      onChange={(e) => setLoginEmail(e.target.value)}
                      placeholder="you@example.com"
                      className="mt-1.5 w-full rounded-xl border border-slate-200 bg-white px-3.5 py-2.5 text-sm text-slate-900 placeholder:text-slate-400 focus:border-orange-500 focus:ring-2 focus:ring-orange-500/20 focus:outline-none"
                    />
                  </div>

                  <div>
                    <label
                      htmlFor="login-password"
                      className="block text-xs font-semibold text-slate-700"
                    >
                      Password
                    </label>
                    <input
                      id="login-password"
                      type="password"
                      required
                      value={loginPassword}
                      onChange={(e) => setLoginPassword(e.target.value)}
                      placeholder="Enter your password"
                      className="mt-1.5 w-full rounded-xl border border-slate-200 bg-white px-3.5 py-2.5 text-sm text-slate-900 placeholder:text-slate-400 focus:border-orange-500 focus:ring-2 focus:ring-orange-500/20 focus:outline-none"
                    />
                  </div>

                  <button
                    type="submit"
                    disabled={isBusy}
                    className="flex w-full items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-orange-600 to-amber-500 px-4 py-2.5 text-sm font-semibold text-white shadow-sm shadow-orange-600/20 transition hover:from-orange-500 hover:to-amber-500 disabled:cursor-not-allowed disabled:opacity-60"
                  >
                    {submitting ? (
                      <>
                        <Loader2 className="h-4 w-4 animate-spin" />
                        Signing in...
                      </>
                    ) : (
                      <>
                        Sign In to Twiggy Genie
                        <ArrowRight className="h-4 w-4" />
                      </>
                    )}
                  </button>
                </form>
              ) : (
                <form onSubmit={handleSignupSubmit} className="space-y-4">
                  <div className="grid gap-4 sm:grid-cols-2">
                    <div>
                      <label
                        htmlFor="signup-name"
                        className="block text-xs font-semibold text-slate-700"
                      >
                        Full name
                      </label>
                      <input
                        id="signup-name"
                        type="text"
                        required
                        value={name}
                        onChange={(e) => setName(e.target.value)}
                        placeholder="Aarav Mehta"
                        className="mt-1.5 w-full rounded-xl border border-slate-200 bg-white px-3.5 py-2 text-sm text-slate-900 placeholder:text-slate-400 focus:border-orange-500 focus:ring-2 focus:ring-orange-500/20 focus:outline-none"
                      />
                    </div>

                    <div>
                      <label
                        htmlFor="signup-email"
                        className="block text-xs font-semibold text-slate-700"
                      >
                        Email address
                      </label>
                      <input
                        id="signup-email"
                        type="email"
                        required
                        value={signupEmail}
                        onChange={(e) => setSignupEmail(e.target.value)}
                        placeholder="aarav@example.com"
                        className="mt-1.5 w-full rounded-xl border border-slate-200 bg-white px-3.5 py-2 text-sm text-slate-900 placeholder:text-slate-400 focus:border-orange-500 focus:ring-2 focus:ring-orange-500/20 focus:outline-none"
                      />
                    </div>
                  </div>

                  <div className="grid gap-4 sm:grid-cols-3">
                    <div>
                      <label
                        htmlFor="signup-password"
                        className="block text-xs font-semibold text-slate-700"
                      >
                        Password (6+ chars)
                      </label>
                      <input
                        id="signup-password"
                        type="password"
                        required
                        minLength={6}
                        value={signupPassword}
                        onChange={(e) => setSignupPassword(e.target.value)}
                        placeholder="Min 6 chars"
                        className="mt-1.5 w-full rounded-xl border border-slate-200 bg-white px-3.5 py-2 text-sm text-slate-900 placeholder:text-slate-400 focus:border-orange-500 focus:ring-2 focus:ring-orange-500/20 focus:outline-none"
                      />
                    </div>

                    <div>
                      <label
                        htmlFor="signup-city"
                        className="block text-xs font-semibold text-slate-700"
                      >
                        City
                      </label>
                      <select
                        id="signup-city"
                        value={city}
                        onChange={(e) => setCity(e.target.value)}
                        className="mt-1.5 w-full rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm text-slate-900 focus:border-orange-500 focus:ring-2 focus:ring-orange-500/20 focus:outline-none"
                      >
                        {CITIES.map((c) => (
                          <option key={c} value={c}>
                            {c}
                          </option>
                        ))}
                      </select>
                    </div>

                    <div>
                      <label
                        htmlFor="signup-budget"
                        className="block text-xs font-semibold text-slate-700"
                      >
                        Default Budget (₹)
                      </label>
                      <input
                        id="signup-budget"
                        type="number"
                        min={50}
                        step={50}
                        required
                        value={budget}
                        onChange={(e) => setBudget(e.target.value)}
                        className="mt-1.5 w-full rounded-xl border border-slate-200 bg-white px-3.5 py-2 text-sm text-slate-900 focus:border-orange-500 focus:ring-2 focus:ring-orange-500/20 focus:outline-none"
                      />
                    </div>
                  </div>

                  <div>
                    <label
                      htmlFor="signup-address"
                      className="block text-xs font-semibold text-slate-700"
                    >
                      Delivery Address
                    </label>
                    <input
                      id="signup-address"
                      type="text"
                      value={address}
                      onChange={(e) => setAddress(e.target.value)}
                      placeholder="12th Main, Indiranagar (optional)"
                      className="mt-1.5 w-full rounded-xl border border-slate-200 bg-white px-3.5 py-2 text-sm text-slate-900 placeholder:text-slate-400 focus:border-orange-500 focus:ring-2 focus:ring-orange-500/20 focus:outline-none"
                    />
                  </div>

                  <div>
                    <span className="block text-xs font-semibold text-slate-700">
                      Dietary Preference
                    </span>
                    <div className="mt-1.5 grid grid-cols-2 gap-2 sm:grid-cols-4">
                      {DIET_OPTIONS.map((option) => {
                        const active = diet === option.value
                        return (
                          <button
                            key={option.value}
                            type="button"
                            onClick={() => setDiet(option.value)}
                            className={`rounded-xl border px-3 py-2 text-left transition ${
                              active
                                ? 'border-orange-500 bg-orange-50 text-orange-900 ring-1 ring-orange-500'
                                : 'border-slate-200 bg-white text-slate-700 hover:border-slate-300'
                            }`}
                          >
                            <div className="text-xs font-semibold">
                              {option.label}
                            </div>
                            <div className="text-[10px] text-slate-500">
                              {option.description}
                            </div>
                          </button>
                        )
                      })}
                    </div>
                  </div>

                  <div>
                    <span className="block text-xs font-semibold text-slate-700">
                      Allergens to Block
                    </span>
                    <div className="mt-1.5 flex flex-wrap gap-2">
                      {ALLERGEN_OPTIONS.map((item) => {
                        const selected = allergens.includes(item.value)
                        return (
                          <button
                            key={item.value}
                            type="button"
                            onClick={() => toggleAllergen(item.value)}
                            className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-xs font-medium transition ${
                              selected
                                ? 'border-rose-300 bg-rose-50 text-rose-800'
                                : 'border-slate-200 bg-white text-slate-600 hover:border-slate-300'
                            }`}
                          >
                            {selected && <Check className="h-3 w-3" />}
                            {item.label}
                          </button>
                        )
                      })}
                    </div>
                  </div>

                  <button
                    type="submit"
                    disabled={isBusy}
                    className="flex w-full items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-orange-600 to-amber-500 px-4 py-2.5 text-sm font-semibold text-white shadow-sm shadow-orange-600/20 transition hover:from-orange-500 hover:to-amber-500 disabled:cursor-not-allowed disabled:opacity-60"
                  >
                    {submitting ? (
                      <>
                        <Loader2 className="h-4 w-4 animate-spin" />
                        Creating profile...
                      </>
                    ) : (
                      <>
                        Create Account &amp; Start Ordering
                        <ArrowRight className="h-4 w-4" />
                      </>
                    )}
                  </button>
                </form>
              )}
            </div>
          </div>
        </div>
      </div>
    </div>
  )
}
