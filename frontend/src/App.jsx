import { useCallback, useState } from 'react'
import {
  Loader2,
  MessageSquare,
  PackageCheck,
  ShoppingBag,
  Sparkles,
} from 'lucide-react'
import AuthScreen from './components/AuthScreen'
import ChatPanel from './components/ChatPanel'
import ProfileBar from './components/ProfileBar'
import ProfileModal from './components/ProfileModal'
import { useAuth } from './context/AuthContext'

export default function App() {
  const { initializing, isAuthenticated } = useAuth()
  const [profileModalOpen, setProfileModalOpen] = useState(false)
  const [activeMobileTab, setActiveMobileTab] = useState('chat')
  const [chatSessionVersion, setChatSessionVersion] = useState(0)
  const [liveCart, setLiveCart] = useState(null)
  const [latestOrder, setLatestOrder] = useState(null)

  const handleCartUpdated = useCallback((cart) => {
    setLiveCart(cart || null)
  }, [])

  const handleOrderPlaced = useCallback((order) => {
    setLatestOrder(order || null)
  }, [])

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

  const cartItemCount = liveCart?.item_count || 0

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
            {cartItemCount > 0 && (
              <span className="rounded-full bg-orange-600 px-1.5 py-0.2 text-[10px] text-white">
                {cartItemCount}
              </span>
            )}
          </button>
        </div>
      </div>

      {/* Responsive 2-Column Main Workspace (~68% Chat / ~32% Cart & Orders) */}
      <main className="mx-auto flex w-full max-w-7xl flex-1 flex-col gap-5 p-4 sm:p-6 lg:flex-row">
        {/* Left / Center (~68%): Streaming Genie Chat Panel */}
        <section
          className={`flex min-h-[580px] flex-col overflow-hidden rounded-3xl border border-slate-200/90 bg-white shadow-sm lg:h-[calc(100vh-7.5rem)] lg:w-[68%] ${
            activeMobileTab === 'chat' ? 'flex' : 'hidden lg:flex'
          }`}
        >
          <ChatPanel
            onCartUpdated={handleCartUpdated}
            onOrderPlaced={handleOrderPlaced}
            resetSignal={chatSessionVersion}
          />
        </section>

        {/* Right (~32%): Live Cart & Order Tracker Slot */}
        <aside
          className={`flex min-h-[580px] flex-col rounded-3xl border border-slate-200/90 bg-white shadow-sm lg:h-[calc(100vh-7.5rem)] lg:w-[32%] ${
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
            {cartItemCount > 0 && (
              <span className="rounded-full bg-orange-100 px-2.5 py-0.5 text-xs font-bold text-orange-800">
                {cartItemCount} item{cartItemCount === 1 ? '' : 's'}
              </span>
            )}
          </div>

          <div className="flex flex-1 flex-col justify-between overflow-y-auto p-5">
            {liveCart && liveCart.items?.length > 0 ? (
              <div className="space-y-3">
                <div className="rounded-2xl border border-orange-100 bg-orange-50/50 p-3.5">
                  <div className="text-xs font-bold text-slate-900">
                    {liveCart.restaurant_name}
                  </div>
                  <div className="mt-0.5 text-[11px] text-slate-500">
                    ETA ~{liveCart.estimated_eta_mins} mins · Total ₹
                    {Number(liveCart.total).toFixed(2)}
                  </div>
                  <ul className="mt-2.5 space-y-1.5 border-t border-orange-100 pt-2 text-xs text-slate-700">
                    {liveCart.items.map((item) => (
                      <li
                        key={item.dish_id}
                        className="flex items-center justify-between gap-2"
                      >
                        <span className="truncate">
                          {item.quantity}× {item.name}
                        </span>
                        <span className="shrink-0 font-semibold">
                          ₹{Number(item.line_total).toFixed(0)}
                        </span>
                      </li>
                    ))}
                  </ul>
                </div>
              </div>
            ) : (
              <div className="flex flex-1 flex-col items-center justify-center text-center">
                <div className="flex h-12 w-12 items-center justify-center rounded-2xl bg-slate-100 text-slate-500">
                  <PackageCheck className="h-6 w-6" />
                </div>
                <h3 className="mt-3 text-sm font-bold text-slate-900">
                  Cart &amp; Order Tracker Slot
                </h3>
                <p className="mt-1 max-w-xs text-xs leading-relaxed text-slate-500">
                  Updates live via Genie&apos;s <code className="rounded bg-slate-100 px-1">cart_updated</code> and{' '}
                  <code className="rounded bg-slate-100 px-1">order_placed</code> SSE events. Full interactive controls arrive in the next phase.
                </p>
              </div>
            )}

            {latestOrder && (
              <div className="mt-4 rounded-2xl border border-emerald-200 bg-emerald-50/70 p-3.5 text-xs">
                <div className="font-bold text-emerald-900">
                  Order Placed: {latestOrder.id}
                </div>
                <div className="mt-0.5 text-emerald-800">
                  {latestOrder.restaurant_name} · Status: {latestOrder.status}
                </div>
              </div>
            )}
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
