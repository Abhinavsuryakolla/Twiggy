import { useCallback, useState } from 'react'
import {
  Loader2,
  MessageSquare,
  Package,
  Radio,
  ShoppingBag,
  Sparkles,
} from 'lucide-react'
import AuthScreen from './components/AuthScreen'
import CartPanel from './components/CartPanel'
import ChatPanel from './components/ChatPanel'
import OrderTracker from './components/OrderTracker'
import ProfileBar from './components/ProfileBar'
import ProfileModal from './components/ProfileModal'
import { useAuth } from './context/AuthContext'

export default function App() {
  const { user, initializing, isAuthenticated } = useAuth()
  const [profileModalOpen, setProfileModalOpen] = useState(false)
  const [activeMobileTab, setActiveMobileTab] = useState('chat')
  const [rightPanelTab, setRightPanelTab] = useState('cart')
  const [chatSessionVersion, setChatSessionVersion] = useState(0)

  const [liveCart, setLiveCart] = useState(null)
  const [latestOrder, setLatestOrder] = useState(null)
  const [queuedPrompt, setQueuedPrompt] = useState(null)
  const [latestOrderNotice, setLatestOrderNotice] = useState(null)

  const handleCartUpdated = useCallback((cart) => {
    setLiveCart(cart || null)
  }, [])

  const handleOrderPlaced = useCallback((order) => {
    setLatestOrder(order || null)
    setRightPanelTab('orders')
  }, [])

  const handleOrderStatusTransition = useCallback((order) => {
    if (!order?.id) return
    setLatestOrderNotice({
      id: `${order.id}-${order.status}-${Date.now()}`,
      order,
    })
  }, [])

  const handlePreviewInChat = useCallback(() => {
    setQueuedPrompt({
      id: Date.now(),
      text: 'Preview my cart so I can confirm and place the order',
    })
    setActiveMobileTab('chat')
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
  const hasLiveOrder =
    Boolean(latestOrder?.status) &&
    latestOrder.status !== 'DELIVERED' &&
    latestOrder.status !== 'CANCELLED'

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
            queuedPrompt={queuedPrompt}
            latestOrderNotice={latestOrderNotice}
          />
        </section>

        {/* Right (~32%): Live Cart & Order Tracker */}
        <aside
          className={`flex min-h-[580px] flex-col overflow-hidden rounded-3xl border border-slate-200/90 bg-white shadow-sm lg:h-[calc(100vh-7.5rem)] lg:w-[32%] ${
            activeMobileTab === 'cart' ? 'flex' : 'hidden lg:flex'
          }`}
        >
          {/* Sidebar Tabs */}
          <div className="border-b border-slate-100 p-3">
            <div className="grid grid-cols-2 gap-1 rounded-xl bg-slate-100 p-1">
              <button
                type="button"
                onClick={() => setRightPanelTab('cart')}
                className={`flex items-center justify-center gap-1.5 rounded-lg py-1.5 text-xs font-semibold transition ${
                  rightPanelTab === 'cart'
                    ? 'bg-white text-slate-900 shadow-xs'
                    : 'text-slate-600 hover:text-slate-900'
                }`}
              >
                <ShoppingBag className="h-3.5 w-3.5 text-orange-600" />
                <span>Live Cart</span>
                {cartItemCount > 0 && (
                  <span className="rounded-full bg-orange-600 px-1.5 text-[10px] font-bold text-white">
                    {cartItemCount}
                  </span>
                )}
              </button>

              <button
                type="button"
                onClick={() => setRightPanelTab('orders')}
                className={`flex items-center justify-center gap-1.5 rounded-lg py-1.5 text-xs font-semibold transition ${
                  rightPanelTab === 'orders'
                    ? 'bg-white text-slate-900 shadow-xs'
                    : 'text-slate-600 hover:text-slate-900'
                }`}
              >
                <Package className="h-3.5 w-3.5 text-amber-600" />
                <span>Orders</span>
                {hasLiveOrder && (
                  <Radio className="h-3 w-3 animate-pulse text-emerald-600" />
                )}
              </button>
            </div>
          </div>

          {/* Keep both panels mounted so SSE order tracking persists across tab switches */}
          <div
            className={`min-h-0 flex-1 flex-col ${
              rightPanelTab === 'cart' ? 'flex' : 'hidden'
            }`}
          >
            <CartPanel
              cart={liveCart}
              onCartChange={handleCartUpdated}
              onPreviewInChat={handlePreviewInChat}
              userBudget={user?.budget}
            />
          </div>

          <div
            className={`min-h-0 flex-1 flex-col ${
              rightPanelTab === 'orders' ? 'flex' : 'hidden'
            }`}
          >
            <OrderTracker
              latestOrder={latestOrder}
              onOrderUpdated={setLatestOrder}
              onOrderStatusTransition={handleOrderStatusTransition}
            />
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
