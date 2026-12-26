import { useEffect, useState } from 'react'
import {
  AlertCircle,
  AlertTriangle,
  Clock,
  Loader2,
  Minus,
  Plus,
  ShieldAlert,
  ShoppingBag,
  Sparkles,
  Trash2,
} from 'lucide-react'
import * as api from '../lib/api'

function VegIndicator({ vegType }) {
  const styles =
    vegType === 'veg'
      ? { border: 'border-emerald-600', dot: 'bg-emerald-600', title: 'Veg' }
      : vegType === 'egg'
        ? { border: 'border-amber-500', dot: 'bg-amber-500', title: 'Egg' }
        : { border: 'border-rose-600', dot: 'bg-rose-600', title: 'Non-Veg' }

  return (
    <span
      title={styles.title}
      className={`mt-1 inline-flex h-3.5 w-3.5 shrink-0 items-center justify-center rounded-xs border ${styles.border}`}
    >
      <span className={`h-1.5 w-1.5 rounded-full ${styles.dot}`} />
    </span>
  )
}

export default function CartPanel({
  cart,
  onCartChange,
  onPreviewInChat,
  userBudget = 500,
}) {
  const [loadingInitial, setLoadingInitial] = useState(!cart)
  const [mutatingDishId, setMutatingDishId] = useState(null)
  const [clearing, setClearing] = useState(false)
  const [error, setError] = useState('')

  useEffect(() => {
    let cancelled = false
    async function fetchInitialCart() {
      try {
        const data = await api.getCart()
        if (!cancelled) {
          onCartChange?.(data)
        }
      } catch (err) {
        if (!cancelled) {
          setError(err?.message || 'Unable to load cart.')
        }
      } finally {
        if (!cancelled) setLoadingInitial(false)
      }
    }
    fetchInitialCart()
    return () => {
      cancelled = true
    }
  }, [onCartChange])

  const handleQuantityChange = async (dishId, nextQty) => {
    setError('')
    setMutatingDishId(dishId)
    try {
      const updated =
        nextQty <= 0
          ? await api.removeCartItem(dishId)
          : await api.updateCartItem(dishId, nextQty)
      onCartChange?.(updated)
    } catch (err) {
      setError(err?.message || 'Failed to update cart item.')
    } finally {
      setMutatingDishId(null)
    }
  }

  const handleRemoveItem = async (dishId) => {
    setError('')
    setMutatingDishId(dishId)
    try {
      const updated = await api.removeCartItem(dishId)
      onCartChange?.(updated)
    } catch (err) {
      setError(err?.message || 'Failed to remove item.')
    } finally {
      setMutatingDishId(null)
    }
  }

  const handleClearCart = async () => {
    setError('')
    setClearing(true)
    try {
      const updated = await api.clearCart()
      onCartChange?.(updated)
    } catch (err) {
      setError(err?.message || 'Failed to clear cart.')
    } finally {
      setClearing(false)
    }
  }

  if (loadingInitial) {
    return (
      <div className="flex flex-1 items-center justify-center p-6 text-xs text-slate-500">
        <Loader2 className="mr-2 h-4 w-4 animate-spin text-orange-600" />
        Loading your cart...
      </div>
    )
  }

  const items = cart?.items || []
  if (items.length === 0) {
    return (
      <div className="flex flex-1 flex-col items-center justify-center p-6 text-center">
        <div className="flex h-12 w-12 items-center justify-center rounded-2xl bg-stone-100 text-slate-400">
          <ShoppingBag className="h-6 w-6" />
        </div>
        <h3 className="mt-3 text-sm font-bold text-slate-900">
          Your cart is empty
        </h3>
        <p className="mt-1 max-w-xs text-xs leading-relaxed text-slate-500">
          Ask Genie for dishes matching your diet and budget. Items Genie adds
          appear here immediately.
        </p>
      </div>
    )
  }

  const isBusy = Boolean(mutatingDishId) || clearing

  return (
    <div className="flex flex-1 flex-col justify-between gap-4 overflow-y-auto p-4">
      <div className="space-y-3.5">
        {error && (
          <div className="flex items-start gap-2 rounded-xl border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-800">
            <AlertCircle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-rose-600" />
            <span>{error}</span>
          </div>
        )}

        {/* Restaurant Header */}
        <div className="rounded-2xl border border-slate-200/80 bg-stone-50/70 p-3.5">
          <div className="flex items-start justify-between gap-2">
            <div className="min-w-0">
              <h3 className="truncate text-sm font-bold text-slate-900">
                {cart.restaurant_name || 'Selected Restaurant'}
              </h3>
              <div className="mt-1 flex flex-wrap items-center gap-2 text-[11px] text-slate-600">
                {cart.is_restaurant_open !== null && (
                  <span
                    className={`rounded-full px-2 py-0.5 text-[10px] font-semibold ${
                      cart.is_restaurant_open
                        ? 'bg-emerald-50 text-emerald-700 ring-1 ring-emerald-200'
                        : 'bg-rose-50 text-rose-700 ring-1 ring-rose-200'
                    }`}
                  >
                    {cart.is_restaurant_open ? 'Open' : 'Closed'}
                  </span>
                )}
                {cart.estimated_eta_mins != null && (
                  <span className="inline-flex items-center gap-1 font-medium">
                    <Clock className="h-3 w-3 text-orange-600" />
                    ~{cart.estimated_eta_mins} mins ETA
                  </span>
                )}
              </div>
            </div>

            <button
              type="button"
              disabled={isBusy}
              onClick={handleClearCart}
              className="inline-flex shrink-0 items-center gap-1 rounded-lg px-2 py-1 text-[11px] font-semibold text-slate-500 transition hover:bg-rose-50 hover:text-rose-700 disabled:opacity-50"
            >
              {clearing ? (
                <Loader2 className="h-3 w-3 animate-spin" />
              ) : (
                <Trash2 className="h-3 w-3" />
              )}
              Clear
            </button>
          </div>
        </div>

        {/* High-Value Safety Warning */}
        {cart.requires_high_value_confirmation && (
          <div className="flex items-start gap-2.5 rounded-2xl border border-amber-300 bg-amber-50 p-3 text-xs text-amber-950">
            <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0 text-amber-600" />
            <span>
              <strong>High-Value Guardrail:</strong> Total exceeds ₹2,000 —
              Genie will ask for a double confirmation before placing.
            </span>
          </div>
        )}

        {/* Itemized Dishes */}
        <ul className="divide-y divide-slate-100 rounded-2xl border border-slate-200/80 bg-white">
          {items.map((item) => {
            const mutatingThis = mutatingDishId === item.dish_id
            return (
              <li key={item.dish_id} className="p-3">
                <div className="flex items-start justify-between gap-2">
                  <div className="flex min-w-0 items-start gap-2">
                    <VegIndicator vegType={item.veg_type} />
                    <div className="min-w-0">
                      <div className="flex flex-wrap items-center gap-1.5">
                        <span className="text-xs font-semibold text-slate-900">
                          {item.name}
                        </span>
                        {item.jain_friendly && (
                          <span className="rounded-md bg-teal-50 px-1.5 py-0.5 text-[10px] font-semibold text-teal-800 ring-1 ring-teal-200">
                            Jain
                          </span>
                        )}
                      </div>
                      <div className="mt-0.5 text-[11px] text-slate-500">
                        ₹{Number(item.price).toFixed(0)} each
                      </div>
                    </div>
                  </div>

                  <button
                    type="button"
                    title="Remove item"
                    disabled={isBusy}
                    onClick={() => handleRemoveItem(item.dish_id)}
                    className="rounded-md p-1 text-slate-400 transition hover:bg-rose-50 hover:text-rose-600 disabled:opacity-50"
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                  </button>
                </div>

                <div className="mt-2.5 flex items-center justify-between">
                  <div className="inline-flex items-center rounded-xl border border-slate-200 bg-stone-50">
                    <button
                      type="button"
                      disabled={isBusy}
                      onClick={() =>
                        handleQuantityChange(item.dish_id, item.quantity - 1)
                      }
                      className="px-2 py-1 text-slate-600 transition hover:text-orange-600 disabled:opacity-50"
                    >
                      <Minus className="h-3 w-3" />
                    </button>
                    <span className="min-w-[26px] text-center text-xs font-bold text-slate-900">
                      {mutatingThis ? (
                        <Loader2 className="mx-auto h-3 w-3 animate-spin text-orange-600" />
                      ) : (
                        item.quantity
                      )}
                    </span>
                    <button
                      type="button"
                      disabled={isBusy || item.quantity >= 20}
                      onClick={() =>
                        handleQuantityChange(item.dish_id, item.quantity + 1)
                      }
                      className="px-2 py-1 text-slate-600 transition hover:text-orange-600 disabled:opacity-50"
                    >
                      <Plus className="h-3 w-3" />
                    </button>
                  </div>

                  <span className="text-xs font-bold text-slate-900">
                    ₹{Number(item.line_total).toFixed(2)}
                  </span>
                </div>
              </li>
            )
          })}
        </ul>
      </div>

      {/* Bill Summary & Checkout CTA */}
      <div className="space-y-3 border-t border-slate-100 pt-3">
        <div className="space-y-1.5 rounded-2xl bg-stone-50 p-3.5 text-xs">
          <div className="flex justify-between text-slate-600">
            <span>Subtotal</span>
            <span>₹{Number(cart.subtotal).toFixed(2)}</span>
          </div>
          <div className="flex justify-between text-slate-600">
            <span>Delivery Fee</span>
            <span>₹{Number(cart.delivery_fee).toFixed(2)}</span>
          </div>
          <div className="flex justify-between border-t border-slate-200/80 pt-1.5 text-sm font-bold text-slate-900">
            <span>Total</span>
            <span>₹{Number(cart.total).toFixed(2)}</span>
          </div>

          <div className="pt-1">
            {cart.within_user_budget ? (
              <span className="inline-flex items-center gap-1 rounded-full bg-emerald-50 px-2.5 py-0.5 text-[11px] font-semibold text-emerald-700 ring-1 ring-emerald-200">
                Within ₹{Number(userBudget).toFixed(0)} budget
              </span>
            ) : (
              <span className="inline-flex items-center gap-1 rounded-full bg-amber-50 px-2.5 py-0.5 text-[11px] font-semibold text-amber-800 ring-1 ring-amber-200">
                <AlertTriangle className="h-3 w-3 text-amber-600" />
                Over ₹{Number(userBudget).toFixed(0)} budget
              </span>
            )}
          </div>
        </div>

        <button
          type="button"
          disabled={isBusy}
          onClick={onPreviewInChat}
          className="flex w-full items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-orange-600 to-amber-500 px-4 py-2.5 text-xs font-semibold text-white shadow-sm shadow-orange-600/20 transition hover:from-orange-500 hover:to-amber-500 disabled:opacity-50"
        >
          <Sparkles className="h-3.5 w-3.5" />
          Preview &amp; Checkout in Chat
        </button>
      </div>
    </div>
  )
}
