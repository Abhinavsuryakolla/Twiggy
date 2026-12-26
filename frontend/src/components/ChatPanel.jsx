import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import ReactMarkdown from 'react-markdown'
import {
  AlertCircle,
  Bot,
  Check,
  ChevronDown,
  History,
  Loader2,
  MessageSquarePlus,
  PackageCheck,
  Pencil,
  Send,
  Sparkles,
  Square,
  Trash2,
  User,
} from 'lucide-react'
import { useAuth } from '../context/AuthContext'
import * as api from '../lib/api'
import { formatAllergenLabel, formatDietLabel } from '../lib/constants'
import { streamPostSSE } from '../lib/sse'
import ToolCallTrace from './ToolCallTrace'

function buildStarterPrompts(user) {
  const city = user?.city || 'Bengaluru'
  const dietLabel = formatDietLabel(user?.diet)
  return [
    {
      label: 'Spicy under ₹300 · 30 min',
      prompt: 'Order something spicy under ₹300 arriving in 30 mins',
    },
    {
      label: `Top-rated ${dietLabel} in ${city}`,
      prompt: `Show me top-rated ${dietLabel.toLowerCase()} spots open right now in ${city}`,
    },
    {
      label: 'Order my usual (G2 memory)',
      prompt: 'Order my usual',
    },
    {
      label: 'Test clarifying question',
      prompt: 'I want dinner',
    },
  ]
}

function getQuickConfirmAction(message) {
  if (!message || message.role !== 'assistant' || message.isStreaming) {
    return null
  }
  const calls = Array.isArray(message.toolCalls) ? message.toolCalls : []
  const hasSuccessfulPreview = calls.some(
    (tc) => tc.tool === 'preview_order' && !tc.is_error,
  )
  const hasSuccessfulPlace = calls.some(
    (tc) => tc.tool === 'place_order' && !tc.is_error,
  )

  if (hasSuccessfulPlace) return null

  const blockedHighValue = calls.some((tc) => {
    if (tc.tool !== 'place_order' || !tc.is_error) return false
    const text =
      typeof tc.output === 'string' ? tc.output : JSON.stringify(tc.output || '')
    return (
      text.includes('HIGH_VALUE_CONFIRMATION_REQUIRED') ||
      text.includes('exceeds ₹2,000')
    )
  })

  if (blockedHighValue) {
    return {
      confirmLabel: 'Yes, confirm high-value order (> ₹2,000)',
      confirmText:
        'Yes, I explicitly confirm this high-value order over ₹2,000. Please place it.',
    }
  }

  if (hasSuccessfulPreview) {
    return {
      confirmLabel: 'Yes, place order',
      confirmText: 'Yes, please place the order',
    }
  }

  return null
}

function formatMetricsSummary(metrics) {
  if (!metrics) return null
  const parts = []
  if (typeof metrics.latency_ms === 'number') {
    parts.push(
      metrics.latency_ms < 1000
        ? `${metrics.latency_ms}ms`
        : `${(metrics.latency_ms / 1000).toFixed(1)}s`,
    )
  }
  const totalTokens =
    (metrics.input_tokens || 0) + (metrics.output_tokens || 0)
  if (totalTokens > 0) {
    parts.push(`${totalTokens} tok`)
  }
  if (typeof metrics.estimated_cost_usd === 'number' && metrics.estimated_cost_usd > 0) {
    parts.push(`$${metrics.estimated_cost_usd.toFixed(4)}`)
  }
  return parts.length > 0 ? parts.join(' · ') : null
}

export default function ChatPanel({
  onCartUpdated,
  onOrderPlaced,
  resetSignal = 0,
  queuedPrompt = null,
  latestOrderNotice = null,
}) {
  const { user, token } = useAuth()
  const [sessionId, setSessionId] = useState(null)
  const [sessions, setSessions] = useState([])
  const [historyOpen, setHistoryOpen] = useState(false)
  const [loadingSession, setLoadingSession] = useState(false)

  const [messages, setMessages] = useState([])
  const [inputValue, setInputValue] = useState('')
  const [isStreaming, setIsStreaming] = useState(false)
  const [streamError, setStreamError] = useState('')

  const abortControllerRef = useRef(null)
  const messagesEndRef = useRef(null)
  const textareaRef = useRef(null)
  const prevResetSignalRef = useRef(resetSignal)
  const lastQueuedPromptIdRef = useRef(null)
  const lastOrderNoticeIdRef = useRef(null)
  const sendMessageRef = useRef(null)

  const starterPrompts = useMemo(() => buildStarterPrompts(user), [user])

  const loadSessions = useCallback(async () => {
    try {
      const list = await api.listChatSessions(20)
      setSessions(Array.isArray(list) ? list : [])
    } catch {
      // Ignore silent history fetch errors
    }
  }, [])

  useEffect(() => {
    loadSessions()
  }, [loadSessions])

  useEffect(() => {
    return () => {
      abortControllerRef.current?.abort()
    }
  }, [])

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages, isStreaming])

  const handleStartNewChat = useCallback(() => {
    abortControllerRef.current?.abort()
    abortControllerRef.current = null
    setIsStreaming(false)
    setSessionId(null)
    setMessages([])
    setStreamError('')
    setHistoryOpen(false)
    textareaRef.current?.focus()
  }, [])

  useEffect(() => {
    if (prevResetSignalRef.current !== resetSignal) {
      prevResetSignalRef.current = resetSignal
      handleStartNewChat()
    }
  }, [resetSignal, handleStartNewChat])

  const handleSelectSession = async (targetSessionId) => {
    if (!targetSessionId || isStreaming) return
    setLoadingSession(true)
    setStreamError('')
    try {
      const detail = await api.getChatSession(targetSessionId)
      setSessionId(detail.session_id)
      const hydrated = (detail.messages || []).map((msg, idx) => ({
        id: `${detail.session_id}-${idx}`,
        role: msg.role,
        content: msg.content || '',
        toolCalls: Array.isArray(msg.tool_calls)
          ? msg.tool_calls.map((tc, tcIdx) => ({
              id: `${detail.session_id}-${idx}-tc-${tcIdx}`,
              tool: tc.tool,
              args: tc.args || {},
              output: tc.output,
              is_error: Boolean(tc.is_error),
              status: tc.is_error ? 'error' : 'done',
            }))
          : [],
        isStreaming: false,
        metrics: null,
      }))
      setMessages(hydrated)
      setHistoryOpen(false)
    } catch (err) {
      setStreamError(err?.message || 'Failed to load chat session.')
    } finally {
      setLoadingSession(false)
    }
  }

  const handleDeleteSession = async (e, targetSessionId) => {
    e.stopPropagation()
    try {
      await api.deleteChatSession(targetSessionId)
      setSessions((prev) =>
        prev.filter((item) => item.session_id !== targetSessionId),
      )
      if (sessionId === targetSessionId) {
        handleStartNewChat()
      }
    } catch (err) {
      setStreamError(err?.message || 'Failed to delete session.')
    }
  }

  const handleStopStreaming = () => {
    abortControllerRef.current?.abort()
  }

  const sendMessage = async (rawText) => {
    const trimmed = String(rawText ?? inputValue).trim()
    if (!trimmed || isStreaming) return

    setStreamError('')
    setInputValue('')
    setHistoryOpen(false)

    const userMsgId = `user-${Date.now()}`
    const assistantMsgId = `assistant-${Date.now()}`

    setMessages((prev) => [
      ...prev,
      {
        id: userMsgId,
        role: 'user',
        content: trimmed,
        toolCalls: [],
        isStreaming: false,
      },
      {
        id: assistantMsgId,
        role: 'assistant',
        content: '',
        toolCalls: [],
        isStreaming: true,
        metrics: null,
      },
    ])

    const controller = new AbortController()
    abortControllerRef.current = controller
    setIsStreaming(true)

    const updateAssistant = (updater) => {
      setMessages((prev) =>
        prev.map((msg) => (msg.id === assistantMsgId ? updater(msg) : msg)),
      )
    }

    const result = await streamPostSSE(
      '/api/chat',
      {
        message: trimmed,
        session_id: sessionId,
      },
      token,
      {
        signal: controller.signal,
        onEvent: (event) => {
          const type = event?.type
          if (type === 'session' && event.session_id) {
            setSessionId(event.session_id)
          } else if (type === 'token') {
            const delta = event.content || ''
            if (delta) {
              updateAssistant((msg) => ({
                ...msg,
                content: `${msg.content}${delta}`,
              }))
            }
          } else if (type === 'tool_start') {
            updateAssistant((msg) => ({
              ...msg,
              toolCalls: [
                ...msg.toolCalls,
                {
                  id: `${assistantMsgId}-tc-${msg.toolCalls.length}`,
                  tool: event.tool,
                  args: event.args || {},
                  output: null,
                  is_error: false,
                  status: 'running',
                },
              ],
            }))
          } else if (type === 'tool_end') {
            updateAssistant((msg) => {
              const updatedCalls = [...msg.toolCalls]
              const matchIndex = updatedCalls.findIndex(
                (tc) => tc.tool === event.tool && tc.status === 'running',
              )
              const nextEntry = {
                tool: event.tool,
                output: event.output,
                is_error: Boolean(event.is_error),
                status: event.is_error ? 'error' : 'done',
              }
              if (matchIndex !== -1) {
                updatedCalls[matchIndex] = {
                  ...updatedCalls[matchIndex],
                  ...nextEntry,
                }
              } else {
                updatedCalls.push({
                  id: `${assistantMsgId}-tc-${updatedCalls.length}`,
                  args: {},
                  ...nextEntry,
                })
              }
              return { ...msg, toolCalls: updatedCalls }
            })
          } else if (type === 'cart_updated') {
            onCartUpdated?.(event.cart)
          } else if (type === 'order_placed') {
            onOrderPlaced?.(event.order)
          } else if (type === 'done') {
            if (event.session_id) {
              setSessionId(event.session_id)
            }
            updateAssistant((msg) => ({
              ...msg,
              isStreaming: false,
              metrics: event.metrics || null,
            }))
          } else if (type === 'error') {
            const errMsg = event.message || 'Genie encountered an error.'
            setStreamError(errMsg)
            updateAssistant((msg) => ({
              ...msg,
              content: msg.content || `Error: ${errMsg}`,
              isStreaming: false,
            }))
          }
        },
        onError: (err) => {
          setStreamError(err?.message || 'Connection interrupted.')
        },
      },
    )

    updateAssistant((msg) => ({
      ...msg,
      isStreaming: false,
      toolCalls: msg.toolCalls.map((tc) =>
        tc.status === 'running' ? { ...tc, status: 'done' } : tc,
      ),
      content:
        result?.aborted && !msg.content
          ? '*(Stopped)*'
          : msg.content,
    }))

    setIsStreaming(false)
    abortControllerRef.current = null
    loadSessions()
  }

  sendMessageRef.current = sendMessage

  useEffect(() => {
    if (!queuedPrompt?.id || lastQueuedPromptIdRef.current === queuedPrompt.id) {
      return
    }
    lastQueuedPromptIdRef.current = queuedPrompt.id
    sendMessageRef.current?.(queuedPrompt.text)
  }, [queuedPrompt])

  useEffect(() => {
    if (
      !latestOrderNotice?.id ||
      lastOrderNoticeIdRef.current === latestOrderNotice.id
    ) {
      return
    }
    lastOrderNoticeIdRef.current = latestOrderNotice.id
    const ord = latestOrderNotice.order
    if (!ord) return
    setMessages((prev) => [
      ...prev,
      {
        id: `status-${latestOrderNotice.id}`,
        role: 'status',
        order: ord,
      },
    ])
  }, [latestOrderNotice])

  const handleKeyDown = (e) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault()
      sendMessage()
    }
  }

  const handleEditCartClick = () => {
    setInputValue('Swap or update my cart: ')
    textareaRef.current?.focus()
  }

  const activeSessionTitle =
    sessions.find((s) => s.session_id === sessionId)?.title ||
    (sessionId ? 'Active Conversation' : 'New Conversation')

  const allergensText =
    user?.allergens?.length > 0
      ? user.allergens.map(formatAllergenLabel).join(', ')
      : 'none'

  return (
    <div className="flex h-full min-h-[580px] flex-col">
      {/* Chat Header + Session Switcher */}
      <div className="relative flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 px-4 py-3 sm:px-5">
        <div className="flex min-w-0 items-center gap-2.5">
          <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-xl bg-orange-50 text-orange-600">
            <Bot className="h-4.5 w-4.5" />
          </div>
          <div className="min-w-0">
            <div className="flex items-center gap-2">
              <h2 className="truncate text-sm font-bold text-slate-900">
                {activeSessionTitle}
              </h2>
              <span className="hidden rounded-full bg-emerald-50 px-2 py-0.5 text-[10px] font-semibold text-emerald-700 ring-1 ring-emerald-200 sm:inline-block">
                MCP Guardrails Active
              </span>
            </div>
            <p className="truncate text-[11px] text-slate-500">
              {user?.city} · {formatDietLabel(user?.diet)} · Allergens:{' '}
              {allergensText}
            </p>
          </div>
        </div>

        <div className="flex items-center gap-1.5">
          <button
            type="button"
            disabled={isStreaming}
            onClick={() => setHistoryOpen((prev) => !prev)}
            className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 bg-white px-2.5 py-1.5 text-xs font-semibold text-slate-700 transition hover:bg-slate-50 disabled:opacity-50"
          >
            <History className="h-3.5 w-3.5 text-slate-500" />
            <span>History ({sessions.length})</span>
            <ChevronDown className="h-3 w-3 text-slate-400" />
          </button>

          <button
            type="button"
            onClick={handleStartNewChat}
            className="inline-flex items-center gap-1 rounded-xl border border-orange-200 bg-orange-50 px-2.5 py-1.5 text-xs font-semibold text-orange-800 transition hover:bg-orange-100"
          >
            <MessageSquarePlus className="h-3.5 w-3.5" />
            <span className="hidden sm:inline">New</span>
          </button>
        </div>

        {/* Collapsible Session History Dropdown */}
        {historyOpen && (
          <div className="absolute top-full right-4 z-20 mt-1.5 w-80 max-w-[calc(100vw-2rem)] overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-xl">
            <div className="flex items-center justify-between border-b border-slate-100 bg-stone-50 px-3.5 py-2.5">
              <span className="text-xs font-bold text-slate-800">
                Recent Chats
              </span>
              <button
                type="button"
                onClick={handleStartNewChat}
                className="text-[11px] font-semibold text-orange-600 hover:underline"
              >
                + Start New Chat
              </button>
            </div>
            <div className="max-h-64 overflow-y-auto p-1.5">
              {sessions.length === 0 ? (
                <p className="px-3 py-4 text-center text-xs text-slate-500">
                  No saved chat sessions yet.
                </p>
              ) : (
                sessions.map((item) => {
                  const active = item.session_id === sessionId
                  return (
                    <div
                      key={item.session_id}
                      onClick={() => handleSelectSession(item.session_id)}
                      role="button"
                      tabIndex={0}
                      onKeyDown={(e) => {
                        if (e.key === 'Enter') handleSelectSession(item.session_id)
                      }}
                      className={`group flex cursor-pointer items-center justify-between gap-2 rounded-xl px-3 py-2 text-left transition ${
                        active
                          ? 'bg-orange-50 text-orange-950'
                          : 'hover:bg-slate-50'
                      }`}
                    >
                      <div className="min-w-0">
                        <div className="truncate text-xs font-semibold text-slate-800">
                          {item.title || 'Untitled chat'}
                        </div>
                        <div className="text-[10px] text-slate-500">
                          {item.message_count} messages
                        </div>
                      </div>
                      <button
                        type="button"
                        title="Delete chat"
                        onClick={(e) => handleDeleteSession(e, item.session_id)}
                        className="rounded-lg p-1 text-slate-400 opacity-70 transition hover:bg-rose-50 hover:text-rose-600 group-hover:opacity-100"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </button>
                    </div>
                  )
                })
              )}
            </div>
          </div>
        )}
      </div>

      {/* Messages Area */}
      <div className="flex-1 space-y-4 overflow-y-auto p-4 sm:p-5">
        {loadingSession ? (
          <div className="flex h-full items-center justify-center py-12 text-xs text-slate-500">
            <Loader2 className="mr-2 h-4 w-4 animate-spin text-orange-600" />
            Loading conversation...
          </div>
        ) : messages.length === 0 ? (
          <div className="flex h-full flex-col items-center justify-center py-6 text-center">
            <div className="flex h-12 w-12 items-center justify-center rounded-2xl bg-gradient-to-br from-orange-100 to-amber-100 text-orange-600">
              <Sparkles className="h-6 w-6" />
            </div>
            <h3 className="mt-3 text-base font-bold text-slate-900">
              What are you craving, {user?.name?.split(' ')[0] || 'there'}?
            </h3>
            <p className="mt-1 max-w-md text-xs leading-relaxed text-slate-500">
              Ask Genie to discover safe restaurants, manage your cart, or
              repeat past favorites. You&apos;ll always review a live preview
              before placing an order.
            </p>

            <div className="mt-5 grid w-full max-w-xl gap-2.5 sm:grid-cols-2">
              {starterPrompts.map((starter) => (
                <button
                  key={starter.prompt}
                  type="button"
                  onClick={() => sendMessage(starter.prompt)}
                  className="rounded-2xl border border-slate-200 bg-stone-50/70 p-3 text-left transition hover:border-orange-300 hover:bg-orange-50/50"
                >
                  <div className="text-[11px] font-semibold text-orange-700">
                    {starter.label}
                  </div>
                  <div className="mt-0.5 text-xs text-slate-700">
                    &ldquo;{starter.prompt}&rdquo;
                  </div>
                </button>
              ))}
            </div>
          </div>
        ) : (
          messages.map((msg, idx) => {
            const isUser = msg.role === 'user'
            const isLatest = idx === messages.length - 1
            const quickConfirm = isLatest ? getQuickConfirmAction(msg) : null
            const metricsLabel = formatMetricsSummary(msg.metrics)

            if (msg.role === 'status' && msg.order) {
              const ord = msg.order
              const prettyStatus = String(ord.status || '').replace(/_/g, ' ')
              const isCancelled = ord.status === 'CANCELLED'
              return (
                <div key={msg.id} className="flex justify-center">
                  <div
                    className={`inline-flex items-center gap-2 rounded-full border px-3.5 py-1.5 text-xs font-medium shadow-2xs ${
                      isCancelled
                        ? 'border-rose-200 bg-rose-50 text-rose-800'
                        : 'border-emerald-200 bg-emerald-50/90 text-emerald-900'
                    }`}
                  >
                    <PackageCheck
                      className={`h-3.5 w-3.5 ${
                        isCancelled ? 'text-rose-600' : 'text-emerald-600'
                      }`}
                    />
                    <span>
                      <strong>Live Order {ord.id}:</strong> {ord.restaurant_name}{' '}
                      is now <strong>{prettyStatus}</strong>
                      {ord.status !== 'DELIVERED' && !isCancelled
                        ? ` (ETA ~${ord.estimated_eta_mins} mins)`
                        : ''}
                    </span>
                  </div>
                </div>
              )
            }

            if (isUser) {
              return (
                <div key={msg.id} className="flex justify-end gap-2.5">
                  <div className="max-w-[82%] rounded-2xl rounded-tr-sm bg-gradient-to-r from-orange-600 to-amber-500 px-4 py-2.5 text-sm text-white shadow-xs">
                    <p className="whitespace-pre-wrap">{msg.content}</p>
                  </div>
                  <div className="flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-orange-100 text-orange-700">
                    <User className="h-3.5 w-3.5" />
                  </div>
                </div>
              )
            }

            return (
              <div key={msg.id} className="flex items-start gap-2.5">
                <div className="flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-slate-900 text-amber-300">
                  <Bot className="h-3.5 w-3.5" />
                </div>

                <div className="min-w-0 max-w-[88%] flex-1">
                  <ToolCallTrace
                    toolCalls={msg.toolCalls}
                    latencyMs={msg.metrics?.latency_ms ?? null}
                    isStreaming={msg.isStreaming}
                  />

                  <div className="rounded-2xl rounded-tl-sm border border-slate-200/80 bg-stone-50/70 px-4 py-3 text-sm text-slate-800">
                    {msg.content ? (
                      <div className="space-y-2 leading-relaxed [&>h1]:text-base [&>h1]:font-bold [&>h2]:text-sm [&>h2]:font-bold [&>h3]:text-sm [&>h3]:font-semibold [&>ol]:list-decimal [&>ol]:pl-5 [&>p]:leading-relaxed [&>ul]:list-disc [&>ul]:space-y-1 [&>ul]:pl-5 [&_strong]:font-semibold [&_strong]:text-slate-950">
                        <ReactMarkdown>{msg.content}</ReactMarkdown>
                        {msg.isStreaming && (
                          <span className="ml-0.5 inline-block h-4 w-1.5 animate-pulse rounded-xs bg-orange-500 align-middle" />
                        )}
                      </div>
                    ) : msg.isStreaming ? (
                      <div className="flex items-center gap-2 text-xs text-slate-500">
                        <Loader2 className="h-3.5 w-3.5 animate-spin text-orange-600" />
                        <span>
                          {msg.toolCalls.some((tc) => tc.status === 'running')
                            ? 'Calling Twiggy MCP tools...'
                            : 'Genie is thinking...'}
                        </span>
                      </div>
                    ) : null}

                    {metricsLabel && !msg.isStreaming && (
                      <div className="mt-2 border-t border-slate-200/70 pt-1.5 text-[10px] font-medium text-slate-400">
                        {metricsLabel}
                      </div>
                    )}
                  </div>

                  {/* Quick-Action Confirmation Chips */}
                  {quickConfirm && !isStreaming && (
                    <div className="mt-2 flex flex-wrap items-center gap-2">
                      <button
                        type="button"
                        onClick={() => sendMessage(quickConfirm.confirmText)}
                        className="inline-flex items-center gap-1.5 rounded-xl bg-emerald-600 px-3 py-1.5 text-xs font-semibold text-white shadow-xs transition hover:bg-emerald-500"
                      >
                        <Check className="h-3.5 w-3.5" />
                        {quickConfirm.confirmLabel}
                      </button>
                      <button
                        type="button"
                        onClick={handleEditCartClick}
                        className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 bg-white px-3 py-1.5 text-xs font-semibold text-slate-700 transition hover:bg-slate-50"
                      >
                        <Pencil className="h-3.5 w-3.5 text-slate-500" />
                        Edit cart
                      </button>
                    </div>
                  )}
                </div>
              </div>
            )
          })
        )}
        <div ref={messagesEndRef} />
      </div>

      {/* Error Banner */}
      {streamError && (
        <div className="mx-4 mb-2 flex items-center justify-between gap-2 rounded-xl border border-rose-200 bg-rose-50 px-3.5 py-2 text-xs text-rose-800 sm:mx-5">
          <div className="flex items-center gap-2">
            <AlertCircle className="h-4 w-4 shrink-0 text-rose-600" />
            <span>{streamError}</span>
          </div>
          <button
            type="button"
            onClick={() => setStreamError('')}
            className="text-[11px] font-semibold text-rose-700 hover:underline"
          >
            Dismiss
          </button>
        </div>
      )}

      {/* Composer */}
      <div className="border-t border-slate-100 p-3 sm:p-4">
        <div className="flex items-end gap-2 rounded-2xl border border-slate-200 bg-stone-50/70 p-2 focus-within:border-orange-400 focus-within:bg-white focus-within:ring-2 focus-within:ring-orange-500/15">
          <textarea
            ref={textareaRef}
            rows={1}
            disabled={isStreaming}
            value={inputValue}
            onChange={(e) => setInputValue(e.target.value)}
            onKeyDown={handleKeyDown}
            placeholder={
              isStreaming
                ? 'Genie is responding...'
                : 'Ask Genie for dishes, spicy/veg filters, cart edits, or order tracking...'
            }
            className="max-h-32 min-h-[38px] flex-1 resize-none bg-transparent px-2 py-1.5 text-sm text-slate-900 placeholder:text-slate-400 focus:outline-none disabled:cursor-not-allowed disabled:opacity-60"
          />

          {isStreaming ? (
            <button
              type="button"
              onClick={handleStopStreaming}
              className="inline-flex shrink-0 items-center gap-1.5 rounded-xl bg-rose-600 px-3.5 py-2 text-xs font-semibold text-white transition hover:bg-rose-500"
            >
              <Square className="h-3.5 w-3.5 fill-current" />
              <span>Stop</span>
            </button>
          ) : (
            <button
              type="button"
              disabled={!inputValue.trim()}
              onClick={() => sendMessage()}
              className="inline-flex shrink-0 items-center gap-1.5 rounded-xl bg-gradient-to-r from-orange-600 to-amber-500 px-3.5 py-2 text-xs font-semibold text-white shadow-xs transition hover:from-orange-500 hover:to-amber-500 disabled:cursor-not-allowed disabled:opacity-50"
            >
              <Send className="h-3.5 w-3.5" />
              <span>Send</span>
            </button>
          )}
        </div>
        <p className="mt-1.5 px-1 text-[10px] text-slate-400">
          Press <kbd className="rounded bg-slate-100 px-1">Enter</kbd> to send,{' '}
          <kbd className="rounded bg-slate-100 px-1">Shift+Enter</kbd> for a new
          line.
        </p>
      </div>
    </div>
  )
}
