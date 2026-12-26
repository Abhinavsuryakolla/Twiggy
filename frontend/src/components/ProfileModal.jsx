import { useEffect, useState } from 'react'
import { AlertCircle, Check, Loader2, X } from 'lucide-react'
import { useAuth } from '../context/AuthContext'
import {
  ALLERGEN_OPTIONS,
  CITIES,
  DIET_OPTIONS,
  normalizeAllergenKey,
} from '../lib/constants'

export default function ProfileModal({ isOpen, onClose }) {
  const { user, updateUserProfile } = useAuth()

  const [name, setName] = useState('')
  const [city, setCity] = useState('Bengaluru')
  const [address, setAddress] = useState('')
  const [diet, setDiet] = useState('veg')
  const [allergens, setAllergens] = useState([])
  const [budget, setBudget] = useState('500')
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')

  useEffect(() => {
    if (isOpen && user) {
      setName(user.name || '')
      setCity(CITIES.includes(user.city) ? user.city : 'Bengaluru')
      setAddress(user.address || '')
      setDiet(user.diet || 'nonveg')
      setAllergens(
        Array.isArray(user.allergens)
          ? user.allergens.map(normalizeAllergenKey)
          : [],
      )
      setBudget(String(user.budget ?? 500))
      setError('')
    }
  }, [isOpen, user])

  useEffect(() => {
    if (!isOpen) return undefined
    const handleKeyDown = (e) => {
      if (e.key === 'Escape' && !saving) onClose()
    }
    window.addEventListener('keydown', handleKeyDown)
    return () => window.removeEventListener('keydown', handleKeyDown)
  }, [isOpen, saving, onClose])

  if (!isOpen || !user) return null

  const toggleAllergen = (value) => {
    setAllergens((prev) =>
      prev.includes(value)
        ? prev.filter((item) => item !== value)
        : [...prev, value],
    )
  }

  const handleSubmit = async (e) => {
    e.preventDefault()
    setError('')
    const numericBudget = Number(budget)
    if (!Number.isFinite(numericBudget) || numericBudget <= 0) {
      setError('Budget must be a positive number in ₹.')
      return
    }
    if (!name.trim()) {
      setError('Name cannot be empty.')
      return
    }

    setSaving(true)
    try {
      await updateUserProfile({
        name: name.trim(),
        city,
        address: address.trim(),
        diet,
        allergens,
        budget: numericBudget,
      })
      onClose()
    } catch (err) {
      setError(err?.message || 'Failed to update profile.')
    } finally {
      setSaving(false)
    }
  }

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/45 p-4 backdrop-blur-xs"
      onClick={() => {
        if (!saving) onClose()
      }}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="profile-modal-title"
        onClick={(e) => e.stopPropagation()}
        className="w-full max-w-lg overflow-hidden rounded-3xl border border-slate-200 bg-white shadow-2xl"
      >
        <div className="flex items-center justify-between border-b border-slate-100 px-6 py-4">
          <div>
            <h2
              id="profile-modal-title"
              className="text-base font-bold text-slate-900"
            >
              Edit Dietary &amp; Delivery Profile
            </h2>
            <p className="text-xs text-slate-500">
              Updates apply immediately to Genie&apos;s prompt and MCP guardrails.
            </p>
          </div>
          <button
            type="button"
            disabled={saving}
            onClick={onClose}
            className="rounded-lg p-1.5 text-slate-400 transition hover:bg-slate-100 hover:text-slate-700"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <form onSubmit={handleSubmit} className="space-y-4 p-6">
          {error && (
            <div className="flex items-start gap-2 rounded-xl border border-rose-200 bg-rose-50 px-3.5 py-2.5 text-xs text-rose-800">
              <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-rose-600" />
              <span>{error}</span>
            </div>
          )}

          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <label
                htmlFor="edit-name"
                className="block text-xs font-semibold text-slate-700"
              >
                Display Name
              </label>
              <input
                id="edit-name"
                type="text"
                required
                value={name}
                onChange={(e) => setName(e.target.value)}
                className="mt-1.5 w-full rounded-xl border border-slate-200 bg-white px-3.5 py-2 text-sm text-slate-900 focus:border-orange-500 focus:ring-2 focus:ring-orange-500/20 focus:outline-none"
              />
            </div>

            <div>
              <label
                htmlFor="edit-city"
                className="block text-xs font-semibold text-slate-700"
              >
                City
              </label>
              <select
                id="edit-city"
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
          </div>

          <div>
            <label
              htmlFor="edit-address"
              className="block text-xs font-semibold text-slate-700"
            >
              Delivery Address
            </label>
            <input
              id="edit-address"
              type="text"
              value={address}
              onChange={(e) => setAddress(e.target.value)}
              placeholder="House / street / landmark"
              className="mt-1.5 w-full rounded-xl border border-slate-200 bg-white px-3.5 py-2 text-sm text-slate-900 placeholder:text-slate-400 focus:border-orange-500 focus:ring-2 focus:ring-orange-500/20 focus:outline-none"
            />
          </div>

          <div>
            <label
              htmlFor="edit-budget"
              className="block text-xs font-semibold text-slate-700"
            >
              Default Budget (₹)
            </label>
            <input
              id="edit-budget"
              type="number"
              min={50}
              step={50}
              required
              value={budget}
              onChange={(e) => setBudget(e.target.value)}
              className="mt-1.5 w-full rounded-xl border border-slate-200 bg-white px-3.5 py-2 text-sm text-slate-900 focus:border-orange-500 focus:ring-2 focus:ring-orange-500/20 focus:outline-none"
            />
          </div>

          <div>
            <span className="block text-xs font-semibold text-slate-700">
              Diet Type
            </span>
            <div className="mt-1.5 grid grid-cols-2 gap-2">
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
                    <div className="text-xs font-semibold">{option.label}</div>
                    <div className="text-[11px] text-slate-500">
                      {option.description}
                    </div>
                  </button>
                )
              })}
            </div>
          </div>

          <div>
            <span className="block text-xs font-semibold text-slate-700">
              Restricted Allergens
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

          <div className="flex items-center justify-end gap-2.5 border-t border-slate-100 pt-4">
            <button
              type="button"
              disabled={saving}
              onClick={onClose}
              className="rounded-xl border border-slate-200 bg-white px-4 py-2 text-xs font-semibold text-slate-700 transition hover:bg-slate-50"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={saving}
              className="inline-flex items-center gap-2 rounded-xl bg-gradient-to-r from-orange-600 to-amber-500 px-4 py-2 text-xs font-semibold text-white shadow-sm transition hover:from-orange-500 hover:to-amber-500 disabled:opacity-60"
            >
              {saving && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
              Save Changes
            </button>
          </div>
        </form>
      </div>
    </div>
  )
}
