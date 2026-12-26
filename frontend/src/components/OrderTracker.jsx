import { useEffect, useRef, useState } from 'react'
import {
  AlertCircle,
  Ban,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Clock,
  Loader2,
  Package,
  Radio,
  Receipt,
} from 'lucide-react'
import { useAuth } from '../context/AuthContext'
import * as api from '../lib/api'
import { streamGetSSE } from '../lib/sse'

const ORDER_STEPS = [
  { key: 'PLACED', label: 'Order Placed' },
  { key: 'ACCEPTED', label: 'Accepted by Kitchen' },
  { key: 'PREPARING', label: 'Preparing Food' },
  { key: 'OUT_FOR_DELIVERY', label: 'Out for Delivery' },
  { key: 'DELIVERED', label: 'Delivered' },
]

const TERMINAL_STATUSES = new Set(['DELIVERED', 'CANCELLED'])

function formatTime(isoString) {
  if (!isoString) return ''
  try {
    return new Date(isoString).toLocaleTimeString([], {
      hour: '2-digit',
      minute: '2-digit',
      second: '2-digit',
    })
  } catch {
    return ''
  }
}

function StatusBadge({ status }) {
  const styles = {
    PLACED: 'bg-orange-50 text-orange-800 ring-orange-200',
    ACCEPTED: 'bg-amber-50 text-amber-800 ring-amber-200',
    PREPARING: 'bg-sky-50 text-sky-800 ring-sky-200',
    OUT_FOR_DELIVERY: 'bg-indigo-50 text-indigo-800 ring-indigo-200',
    DELIVERED: 'bg-emerald-50 text-emerald-800 ring-emerald-200',
    CANCELLED: 'bg-rose-50 text-rose-800 ring-rose-200',
  }
  return (
    <span
      className={`rounded-full px-2.5 py-0.5 text-[10px] font-bold uppercase ring-1 ${
        styles[status] || 'bg-slate-100 text-slate-700 ring-slate-200'
      }`}
    >
      {String(status || '').replace(/_/g, ' ')}
    </span>
  )
}

export default function OrderTracker({
  latestOrder,
  onOrderStatusTransition,
  onOrderUpdated,
}) {
  const { token } = useAuth()
  const [orders, setOrders] = useState([])
  const [activeOrder, setActiveOrder] = useState(null)
  const [loading, setLoading] = useState(true)
  const [cancelling, setCancelling] = useState(false)
  const [error, setError] = useState('')
  const [pastOpen, setPastOpen] = useState(false)
  const [streamConnected, setStreamConnected] = useState(false)

  const lastKnownStatusRef = useRef({})
  const onTransitionRef = useRef(onOrderStatusTransition)
  const onUpdatedRef = useRef(onOrderUpdated)

  useEffect(() => {
    onTransitionRef.current = onOrderStatusTransition
  }, [onOrderStatusTransition])

  useEffect(() => {
    onUpdatedRef.current = onOrderUpdated
  }, [onOrderUpdated])

  // Load initial orders on mount
  useEffect(() => {
    let cancelled = false
    async function loadInitialOrders() {
      try {
        const res = await api.listOrders(20)
        if (cancelled) return
        const fetched = Array.isArray(res?.orders) ? res.orders : []
        setOrders(fetched)
        fetched.forEach((ord) => {
          lastKnownStatusRef.current[ord.id] = ord.status
        })
        const active =
          fetched.find((ord) => !TERMINAL_STATUSES.has(ord.status)) ||
          fetched[0] ||
          null
        setActiveOrder(active)
      } catch (err) {
        if (!cancelled) {
          setError(err?.message || 'Unable to load orders.')
        }
      } finally {
        if (!cancelled) setLoading(false)
      }
    }
    loadInitialOrders()
    return () => {
      cancelled = true
    }
  }, [])

  // Sync when Genie places a new order via SSE
  useEffect(() => {
    if (!latestOrder?.id) return
    lastKnownStatusRef.current[latestOrder.id] = latestOrder.status
    setActiveOrder(latestOrder)
    setOrders((prev) => {
      const remaining = prev.filter((item) => item.id !== latestOrder.id)
      return [latestOrder, ...remaining]
    })
  }, [latestOrder])

  const activeOrderId = activeOrder?.id || null
  const activeOrderStatus = activeOrder?.status || null

  // Stream live order updates whenever active order is non-terminal
  useEffect(() => {
    if (!activeOrderId || !activeOrderStatus || TERMINAL_STATUSES.has(activeOrderStatus)) {
      setStreamConnected(false)
      return undefined
    }

    const controller = new AbortController()
    setStreamConnected(true)

    streamGetSSE(
      `/api/orders/${encodeURIComponent(activeOrderId)}/stream`,
      token,
      {
        signal: controller.signal,
        onEvent: (event) => {
          if (event?.type === 'order_status' && event.order) {
            const incoming = event.order
            const prevStatus = lastKnownStatusRef.current[incoming.id]
            lastKnownStatusRef.current[incoming.id] = incoming.status

            setActiveOrder(incoming)
            setOrders((prev) =>
              prev.map((item) => (item.id === incoming.id ? incoming : item)),
            )
            onUpdatedRef.current?.(incoming)

            if (prevStatus && prevStatus !== incoming.status) {
              onTransitionRef.current?.(incoming)
            }

            if (TERMINAL_STATUSES.has(incoming.status)) {
              setStreamConnected(false)
            }
          } else if (event?.type === 'error' && event.message) {
            setError(event.message)
          }
        },
        onError: (err) => {
          setStreamConnected(false)
          setError(err?.message || 'Live order stream disconnected.')
        },
      },
    )

    return () => {
      controller.abort()
      setStreamConnected(false)
    }
  }, [activeOrderId, activeOrderStatus, token])

  const handleCancelOrder = async () => {
    if (!activeOrder) return
    setError('')
    setCancelling(true)
    try {
      const updated = await api.cancelOrder(activeOrder.id)
      lastKnownStatusRef.current[updated.id] = updated.status
      setActiveOrder(updated)
      setOrders((prev) =>
        prev.map((item) => (item.id === updated.id ? updated : item)),
      )
      onUpdatedRef.current?.(updated)
      onTransitionRef.current?.(updated)
    } catch (err) {
      setError(err?.message || 'Unable to cancel order.')
    } finally {
      setCancelling(false)
    }
  }

  if (loading) {
    return (
      <div className="flex flex-1 items-center justify-center p-6 text-xs text-slate-500">
        <Loader2 className="mr-2 h-4 w-4 animate-spin text-orange-600" />
        Loading orders...
      </div>
    )
  }

  if (!activeOrder) {
    return (
      <div className="flex flex-1 flex-col items-center justify-center p-6 text-center">
        <div className="flex h-12 w-12 items-center justify-center rounded-2xl bg-stone-100 text-slate-400">
          <Package className="h-6 w-6" />
        </div>
        <h3 className="mt-3 text-sm font-bold text-slate-900">
          No orders placed yet
        </h3>
        <p className="mt-1 max-w-xs text-xs leading-relaxed text-slate-500">
          Once you confirm an order with Genie, live delivery milestones stream
          here automatically.
        </p>
      </div>
    )
  }

  const historyByStatus = new Map(
    (activeOrder.status_history || []).map((entry) => [entry.status, entry.at]),
  )
  const currentStepIdx = ORDER_STEPS.findIndex(
    (step) => step.key === activeOrder.status,
  )
  const isCancelled = activeOrder.status === 'CANCELLED'
  const canCancel =
    activeOrder.status === 'PLACED' || activeOrder.status === 'ACCEPTED'
  const pastOrders = orders.filter((item) => item.id !== activeOrder.id)

  return (
    <div className="flex flex-1 flex-col gap-4 overflow-y-auto p-4">
      {error && (
        <div className="flex items-start gap-2 rounded-xl border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-800">
          <AlertCircle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-rose-600" />
          <span>{error}</span>
        </div>
      )}

      {/* Active Order Card */}
      <div className="rounded-2xl border border-slate-200/90 bg-white p-3.5 shadow-xs">
        <div className="flex items-start justify-between gap-2">
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-1.5">
              <code className="text-[11px] font-bold text-slate-600">
                {activeOrder.id}
              </code>
              {streamConnected && (
                <span className="inline-flex items-center gap-1 rounded-full bg-emerald-50 px-2 py-0.5 text-[10px] font-semibold text-emerald-700">
                  <Radio className="h-2.5 w-2.5 animate-pulse" />
                  Live
                </span>
              )}
            </div>
            <h3 className="mt-0.5 truncate text-sm font-bold text-slate-900">
              {activeOrder.restaurant_name}
            </h3>
            <div className="mt-0.5 flex items-center gap-2 text-[11px] text-slate-500">
              <span>₹{Number(activeOrder.total).toFixed(2)}</span>
              <span>·</span>
              <span className="inline-flex items-center gap-1">
                <Clock className="h-3 w-3" />
                ~{activeOrder.estimated_eta_mins} mins
              </span>
            </div>
          </div>

          <StatusBadge status={activeOrder.status} />
        </div>

        {/* Items compact line */}
        <p className="mt-2.5 rounded-xl bg-stone-50 px-2.5 py-1.5 text-[11px] text-slate-700">
          {(activeOrder.items || [])
            .map((item) => `${item.quantity}× ${item.name}`)
            .join(', ')}
        </p>

        {/* Cancelled Banner vs 5-Step Progress Stepper */}
        {isCancelled ? (
          <div className="mt-3 flex items-center gap-2.5 rounded-xl border border-rose-200 bg-rose-50 px-3 py-2.5 text-xs text-rose-800">
            <Ban className="h-4 w-4 shrink-0 text-rose-600" />
            <div>
              <div className="font-semibold">Order Cancelled</div>
              {historyByStatus.get('CANCELLED') && (
                <div className="text-[11px] text-rose-700">
                  Cancelled at {formatTime(historyByStatus.get('CANCELLED'))}
                </div>
              )}
            </div>
          </div>
        ) : (
          <ol className="mt-3.5 space-y-2.5">
            {ORDER_STEPS.map((step, idx) => {
              const reachedAt = historyByStatus.get(step.key)
              const completed =
                Boolean(reachedAt) ||
                (currentStepIdx !== -1 && idx <= currentStepIdx)
              const isCurrent = step.key === activeOrder.status

              return (
                <li key={step.key} className="flex items-start gap-2.5">
                  <div className="flex flex-col items-center">
                    {completed ? (
                      <CheckCircle2
                        className={`h-4 w-4 shrink-0 ${
                          isCurrent && step.key !== 'DELIVERED'
                            ? 'text-orange-600'
                            : 'text-emerald-600'
                        }`}
                      />
                    ) : (
                      <span className="mt-0.5 h-3.5 w-3.5 shrink-0 rounded-full border-2 border-slate-200 bg-white" />
                    )}
                    {idx < ORDER_STEPS.length - 1 && (
                      <span
                        className={`mt-1 h-3 w-0.5 ${
                          completed ? 'bg-emerald-200' : 'bg-slate-200'
                        }`}
                      />
                    )}
                  </div>

                  <div className="-mt-0.5 flex flex-1 items-center justify-between gap-2">
                    <span
                      className={`text-xs ${
                        isCurrent
                          ? 'font-bold text-slate-900'
                          : completed
                            ? 'font-medium text-slate-700'
                            : 'text-slate-400'
                      }`}
                    >
                      {step.label}
                    </span>
                    {reachedAt && (
                      <span className="text-[10px] font-medium text-slate-400">
                        {formatTime(reachedAt)}
                      </span>
                    )}
                  </div>
                </li>
              )
            })}
          </ol>
        )}

        {/* Cancel Action (Only PLACED or ACCEPTED) */}
        {canCancel && (
          <button
            type="button"
            disabled={cancelling}
            onClick={handleCancelOrder}
            className="mt-3.5 flex w-full items-center justify-center gap-1.5 rounded-xl border border-rose-200 bg-rose-50 px-3 py-2 text-xs font-semibold text-rose-700 transition hover:bg-rose-100 disabled:opacity-50"
          >
            {cancelling ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
            ) : (
              <Ban className="h-3.5 w-3.5" />
            )}
            Cancel Order
          </button>
        )}
      </div>

      {/* Collapsible Past Orders */}
      {pastOrders.length > 0 && (
        <div className="overflow-hidden rounded-2xl border border-slate-200/80 bg-stone-50/70">
          <button
            type="button"
            onClick={() => setPastOpen((prev) => !prev)}
            className="flex w-full items-center justify-between px-3.5 py-2.5 text-left transition hover:bg-stone-100/80"
          >
            <span className="inline-flex items-center gap-1.5 text-xs font-bold text-slate-800">
              <Receipt className="h-3.5 w-3.5 text-slate-500" />
              Past Orders ({pastOrders.length})
            </span>
            {pastOpen ? (
              <ChevronDown className="h-3.5 w-3.5 text-slate-400" />
            ) : (
              <ChevronRight className="h-3.5 w-3.5 text-slate-400" />
            )}
          </button>

          {pastOpen && (
            <div className="divide-y divide-slate-200/70 border-t border-slate-200/80 bg-white">
              {pastOrders.map((ord) => (
                <button
                  key={ord.id}
                  type="button"
                  onClick={() => setActiveOrder(ord)}
                  className="flex w-full items-start justify-between gap-2 p-3 text-left transition hover:bg-stone-50"
                >
                  <div className="min-w-0">
                    <div className="truncate text-xs font-semibold text-slate-900">
                      {ord.restaurant_name}
                    </div>
                    <div className="truncate text-[11px] text-slate-500">
                      {(ord.items || [])
                        .map((i) => `${i.quantity}× ${i.name}`)
                        .join(', ')}
                    </div>
                    <div className="mt-0.5 text-[10px] text-slate-400">
                      {ord.id} · ₹{Number(ord.total).toFixed(0)}
                    </div>
                  </div>
                  <StatusBadge status={ord.status} />
                </button>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  )
}
