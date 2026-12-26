import { useState } from 'react'
import {
  Bot,
  Loader2,
  MessageSquare,
  PackageCheck,
  ShoppingBag,
  Sparkles,
} from 'lucide-react'
import AuthScreen from './components/AuthScreen'
import ProfileBar from './components/ProfileBar'
import ProfileModal from './components/ProfileModal'
import { useAuth } from './context/AuthContext'
import { formatAllergenLabel, formatDietLabel } from './lib/constants'

export default function App() {
  const { user, initializing, isAuthenticated } = useAuth()
  const [profileModalOpen, setProfileModalOpen] = useState(false)
  const [activeMobileTab, setActiveMobileTab] = useState('chat')
  const [chatSessionVersion, setChatSessionVersion] = useState(0)

  if (initializing) {
    return (
      <div className="flex min-h-screen flex-col items-center justify-center gap-3 bg-stone-50">
        <div className="flex h-12 w-12 items-center justify-center rounded-2xl bg-gradient-to-br from-orange-500 to-amber-500 text-white shadow-md">
          <Sparkles className="h-6 w-6" />
        </div>
        <div className="flex items-center gap-2 text-sm font-medium text-slate-600">
          <Loader2 className="h-4 w-4 animate-spin text-orange-600" />
          Validating your Twiggy session...
        </div>
      </div>
    )
  }

  if (!isAuthenticated) {
    return <AuthScreen />
  }

  const handleNewChat = () => {
    setChatSessionVersion((v) => v + 1)
    setActiveMobileTab('chat')
  }

  const allergensText =
    user?.allergens?.length > 0
      ? user.allergens.map(formatAllergenLabel).join(', ')
      : 'none'

  return (
    <div className="flex min-h-screen flex-col bg-stone-50 text-slate-900">
      <ProfileBar
        onEditProfile={() => setProfileModalOpen(true)}
        onNewChat={handleNewChat}
      />

      {/* Mobile View Switcher */}
      <div className="border-b border-slate-200 bg-white px-4 py-2 lg:hidden">
        <div className="grid grid-cols-2 gap-1 rounded-xl bg-slate-100 p-1">
          <button
            type="button"
            onClick={() => setActiveMobileTab('chat')}
            className={`flex items-center justify-center gap-1.5 rounded-lg py-1.5 text-xs font-semibold transition ${
              activeMobileTab === 'chat'
                ? 'bg-white text-slate-900 shadow-xs'
                : 'text-slate-600'
            }`}
          >
            <MessageSquare className="h-3.5 w-3.5 text-orange-600" />
            Genie Chat
          </button>
          <button
            type="button"
            onClick={() => setActiveMobileTab('cart')}
            className={`flex items-center justify-center gap-1.5 rounded-lg py-1.5 text-xs font-semibold transition ${
              activeMobileTab === 'cart'
                ? 'bg-white text-slate-900 shadow-xs'
                : 'text-slate-600'
            }`}
          >
            <ShoppingBag className="h-3.5 w-3.5 text-orange-600" />
            Cart &amp; Orders
          </button>
        </div>
      </div>

      {/* Responsive 2-Column Main Workspace (~68% Chat / ~32% Cart & Orders) */}
      <main className="mx-auto flex w-full max-w-7xl flex-1 flex-col gap-5 p-4 sm:p-6 lg:flex-row">
        {/* Left / Center Slot (~68%): Genie Chat Panel */}
        <section
          key={chatSessionVersion}
          className={`flex min-h-[540px] flex-col rounded-3xl border border-slate-200/90 bg-white shadow-sm lg:w-[68%] ${
            activeMobileTab === 'chat' ? 'flex' : 'hidden lg:flex'
          }`}
        >
          <div className="flex items-center justify-between border-b border-slate-100 px-5 py-3.5">
            <div className="flex items-center gap-2.5">
              <div className="flex h-8 w-8 items-center justify-center rounded-xl bg-orange-50 text-orange-600">
                <Bot className="h-4.5 w-4.5" />
              </div>
              <div>
                <h2 className="text-sm font-bold text-slate-900">
                  Genie AI Ordering Assistant
                </h2>
                <p className="text-[11px] text-slate-500">
                  Connected via MCP · {user.city} · {formatDietLabel(user.diet)}
                </p>
              </div>
            </div>
            <span className="rounded-full bg-emerald-50 px-2.5 py-0.5 text-[11px] font-semibold text-emerald-700 ring-1 ring-emerald-200">
              Guardrails Active
            </span>
          </div>

          <div className="flex flex-1 flex-col items-center justify-center p-8 text-center">
            <div className="flex h-14 w-14 items-center justify-center rounded-2xl bg-gradient-to-br from-orange-100 to-amber-100 text-orange-600">
              <Sparkles className="h-7 w-7" />
            </div>
            <h3 className="mt-4 text-base font-bold text-slate-900">
              Genie Chat Panel Ready
            </h3>
            <p className="mt-1.5 max-w-md text-xs leading-relaxed text-slate-600">
              Session #{chatSessionVersion + 1} initialized for{' '}
              <span className="font-semibold text-slate-800">{user.name}</span>{' '}
              ({user.city}, {formatDietLabel(user.diet)}, blocked allergens:{' '}
              {allergensText}, ₹{Number(user.budget).toFixed(0)} budget).
              Streaming SSE chat UI will mount into this slot in the next phase.
            </p>
          </div>
        </section>

        {/* Right Slot (~32%): Live Cart & Order Tracker Panel */}
        <aside
          className={`flex min-h-[540px] flex-col rounded-3xl border border-slate-200/90 bg-white shadow-sm lg:w-[32%] ${
            activeMobileTab === 'cart' ? 'flex' : 'hidden lg:flex'
          }`}
        >
          <div className="flex items-center justify-between border-b border-slate-100 px-5 py-3.5">
            <div className="flex items-center gap-2.5">
              <div className="flex h-8 w-8 items-center justify-center rounded-xl bg-amber-50 text-amber-600">
                <ShoppingBag className="h-4.5 w-4.5" />
              </div>
              <div>
                <h2 className="text-sm font-bold text-slate-900">
                  Live Cart &amp; Orders
                </h2>
                <p className="text-[11px] text-slate-500">
                  Server-verified prices &amp; ETA
                </p>
              </div>
            </div>
          </div>

          <div className="flex flex-1 flex-col items-center justify-center p-6 text-center">
            <div className="flex h-12 w-12 items-center justify-center rounded-2xl bg-slate-100 text-slate-500">
              <PackageCheck className="h-6 w-6" />
            </div>
            <h3 className="mt-3 text-sm font-bold text-slate-900">
              Cart &amp; Order Tracker Slot
            </h3>
            <p className="mt-1 max-w-xs text-xs leading-relaxed text-slate-500">
              Real-time cart items, quantity controls, and SSE delivery stage
              tracking will mount into this sidebar in the next phase.
            </p>
          </div>
        </aside>
      </main>

      <ProfileModal
        isOpen={profileModalOpen}
        onClose={() => setProfileModalOpen(false)}
      />
    </div>
  )
}
