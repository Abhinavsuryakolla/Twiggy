import {
  AlertTriangle,
  IndianRupee,
  Leaf,
  LogOut,
  MapPin,
  MessageSquarePlus,
  ShieldCheck,
  SlidersHorizontal,
  Sparkles,
} from 'lucide-react'
import { useAuth } from '../context/AuthContext'
import { formatAllergenLabel, formatDietLabel } from '../lib/constants'

const DIET_BADGE_STYLES = {
  veg: 'border-emerald-200 bg-emerald-50 text-emerald-800',
  jain: 'border-teal-200 bg-teal-50 text-teal-800',
  eggetarian: 'border-amber-200 bg-amber-50 text-amber-800',
  nonveg: 'border-orange-200 bg-orange-50 text-orange-800',
}

export default function ProfileBar({ onEditProfile, onNewChat }) {
  const { user, logout } = useAuth()
  if (!user) return null

  const dietBadgeStyle =
    DIET_BADGE_STYLES[user.diet] || DIET_BADGE_STYLES.nonveg
  const allergens = Array.isArray(user.allergens) ? user.allergens : []

  return (
    <header className="sticky top-0 z-30 border-b border-slate-200/80 bg-white/95 backdrop-blur-md">
      <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-3 px-4 py-3 sm:px-6">
        {/* Brand + Active Constraints */}
        <div className="flex flex-wrap items-center gap-3 sm:gap-4">
          <div className="flex items-center gap-2.5">
            <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-gradient-to-br from-orange-500 to-amber-500 text-white shadow-sm shadow-orange-500/25">
              <Sparkles className="h-4.5 w-4.5" />
            </div>
            <div>
              <div className="flex items-center gap-2">
                <span className="text-sm font-bold tracking-tight text-slate-900 sm:text-base">
                  Twiggy Genie
                </span>
                <span className="hidden rounded-full bg-orange-50 px-2 py-0.5 text-[10px] font-semibold text-orange-700 ring-1 ring-orange-200 sm:inline-block">
                  MCP Agent
                </span>
              </div>
              <p className="text-[11px] text-slate-500">
                Signed in as <span className="font-medium text-slate-700">{user.name}</span>
              </p>
            </div>
          </div>

          <div className="hidden h-6 w-px bg-slate-200 md:block" />

          {/* Live User Profile Pills */}
          <div className="flex flex-wrap items-center gap-1.5">
            <span
              title={user.address ? `${user.city} · ${user.address}` : user.city}
              className="inline-flex max-w-[240px] items-center gap-1 truncate rounded-full border border-slate-200 bg-slate-50 px-2.5 py-1 text-xs font-medium text-slate-700"
            >
              <MapPin className="h-3.5 w-3.5 shrink-0 text-orange-600" />
              <span className="truncate">
                {user.address ? `${user.city} · ${user.address}` : user.city}
              </span>
            </span>

            <span
              className={`inline-flex items-center gap-1 rounded-full border px-2.5 py-1 text-xs font-semibold ${dietBadgeStyle}`}
            >
              {user.diet === 'veg' || user.diet === 'jain' ? (
                <Leaf className="h-3.5 w-3.5" />
              ) : (
                <ShieldCheck className="h-3.5 w-3.5" />
              )}
              {formatDietLabel(user.diet)}
            </span>

            <span className="inline-flex items-center gap-0.5 rounded-full border border-slate-200 bg-slate-50 px-2.5 py-1 text-xs font-medium text-slate-700">
              <IndianRupee className="h-3 w-3 text-slate-500" />
              {Number(user.budget || 0).toFixed(0)} budget
            </span>

            {allergens.length > 0 ? (
              allergens.map((allergen) => (
                <span
                  key={allergen}
                  className="inline-flex items-center gap-1 rounded-full border border-rose-200 bg-rose-50 px-2.5 py-1 text-xs font-medium text-rose-800"
                >
                  <AlertTriangle className="h-3 w-3 text-rose-600" />
                  No {formatAllergenLabel(allergen)}
                </span>
              ))
            ) : (
              <span className="inline-flex items-center rounded-full border border-slate-200 bg-white px-2.5 py-1 text-xs text-slate-500">
                No allergens
              </span>
            )}
          </div>
        </div>

        {/* Actions */}
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={onNewChat}
            className="inline-flex items-center gap-1.5 rounded-xl border border-orange-200 bg-orange-50 px-3 py-1.5 text-xs font-semibold text-orange-800 transition hover:bg-orange-100"
          >
            <MessageSquarePlus className="h-3.5 w-3.5" />
            <span>New Chat</span>
          </button>

          <button
            type="button"
            onClick={onEditProfile}
            className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 bg-white px-3 py-1.5 text-xs font-semibold text-slate-700 transition hover:bg-slate-50"
          >
            <SlidersHorizontal className="h-3.5 w-3.5 text-slate-500" />
            <span>Edit Profile</span>
          </button>

          <button
            type="button"
            onClick={logout}
            title="Sign out"
            className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 bg-white px-3 py-1.5 text-xs font-semibold text-slate-600 transition hover:border-rose-200 hover:bg-rose-50 hover:text-rose-700"
          >
            <LogOut className="h-3.5 w-3.5" />
            <span className="hidden sm:inline">Logout</span>
          </button>
        </div>
      </div>
    </header>
  )
}
