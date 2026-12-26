import { useState } from 'react'
import {
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Loader2,
  ShieldAlert,
  Wrench,
} from 'lucide-react'

const TOOL_LABELS = {
  search_restaurants: 'search_restaurants',
  get_menu: 'get_menu',
  add_to_cart: 'add_to_cart',
  view_cart: 'view_cart',
  update_cart_item: 'update_cart_item',
  remove_from_cart: 'remove_from_cart',
  clear_cart: 'clear_cart',
  preview_order: 'preview_order',
  place_order: 'place_order',
  track_order: 'track_order',
  cancel_order: 'cancel_order',
}

function extractErrorCode(output) {
  if (!output) return null
  if (typeof output === 'object' && output.error_code) {
    return output.error_code
  }
  const text = typeof output === 'string' ? output : JSON.stringify(output)
  const match = text.match(
    /\b(ALLERGEN_VIOLATION|DIET_VIOLATION|RESTAURANT_CLOSED|DIFFERENT_RESTAURANT|HIGH_VALUE_CONFIRMATION_REQUIRED|CART_MODIFIED_AFTER_PREVIEW|CONFIRMATION_EXPIRED|CONFIRMATION_ALREADY_USED|INVALID_CONFIRMATION_ID|EMPTY_CART|ORDER_CANNOT_BE_CANCELLED|NOT_FOUND)\b/,
  )
  if (match) return match[1]
  if (text.includes('BLOCKED BY SAFETY GUARDRAIL')) return 'SAFETY_GUARDRAIL'
  return null
}

function formatDuration(latencyMs) {
  if (typeof latencyMs !== 'number' || Number.isNaN(latencyMs) || latencyMs <= 0) {
    return null
  }
  if (latencyMs < 1000) return `${latencyMs}ms`
  return `${(latencyMs / 1000).toFixed(1)}s`
}

function OutputPreview({ output, isError }) {
  const [showFull, setShowFull] = useState(false)
  if (output === undefined || output === null) return null

  const formatted =
    typeof output === 'string' ? output : JSON.stringify(output, null, 2)
  const isLong = formatted.length > 360
  const displayed =
    isLong && !showFull ? `${formatted.slice(0, 360)}...` : formatted

  return (
    <div className="mt-1.5">
      <div className="flex items-center justify-between text-[10px] font-semibold tracking-wide text-slate-500 uppercase">
        <span>Output</span>
        {isLong && (
          <button
            type="button"
            onClick={() => setShowFull((v) => !v)}
            className="text-orange-600 hover:underline"
          >
            {showFull ? 'Collapse' : 'Show full'}
          </button>
        )}
      </div>
      <pre
        className={`mt-1 max-h-48 overflow-auto rounded-lg border px-2.5 py-2 text-[11px] leading-relaxed whitespace-pre-wrap break-words ${
          isError
            ? 'border-rose-200 bg-rose-50/80 text-rose-900'
            : 'border-slate-200 bg-slate-50 text-slate-700'
        }`}
      >
        {displayed}
      </pre>
    </div>
  )
}

export default function ToolCallTrace({
  toolCalls = [],
  latencyMs = null,
  isStreaming = false,
}) {
  const [expanded, setExpanded] = useState(false)

  if (!Array.isArray(toolCalls) || toolCalls.length === 0) {
    return null
  }

  const runningCall = [...toolCalls]
    .reverse()
    .find((tc) => tc.status === 'running')
  const errorCount = toolCalls.filter((tc) => tc.is_error).length
  const durationLabel = formatDuration(latencyMs)
  const countLabel =
    toolCalls.length === 1 ? '1 tool' : `${toolCalls.length} tools`

  return (
    <div className="mb-2.5 overflow-hidden rounded-2xl border border-slate-200/90 bg-stone-50/90">
      <button
        type="button"
        onClick={() => setExpanded((prev) => !prev)}
        className="flex w-full items-center justify-between gap-2 px-3 py-2 text-left transition hover:bg-stone-100/80"
      >
        <div className="flex min-w-0 items-center gap-2">
          {runningCall && isStreaming ? (
            <Loader2 className="h-3.5 w-3.5 shrink-0 animate-spin text-orange-600" />
          ) : errorCount > 0 ? (
            <ShieldAlert className="h-3.5 w-3.5 shrink-0 text-rose-600" />
          ) : (
            <Wrench className="h-3.5 w-3.5 shrink-0 text-emerald-600" />
          )}

          <span className="truncate text-xs font-semibold text-slate-700">
            {runningCall && isStreaming
              ? `Running ${runningCall.tool}...`
              : `Used ${countLabel}${durationLabel ? ` · ${durationLabel}` : ''}`}
          </span>

          {errorCount > 0 && (
            <span className="shrink-0 rounded-full bg-rose-100 px-2 py-0.5 text-[10px] font-semibold text-rose-800">
              {errorCount} blocked
            </span>
          )}
        </div>

        <div className="flex shrink-0 items-center gap-1 text-[11px] font-medium text-slate-500">
          <span>{expanded ? 'Hide trace' : 'Trace'}</span>
          {expanded ? (
            <ChevronDown className="h-3.5 w-3.5" />
          ) : (
            <ChevronRight className="h-3.5 w-3.5" />
          )}
        </div>
      </button>

      {expanded && (
        <div className="space-y-2 border-t border-slate-200/80 bg-white p-2.5">
          {toolCalls.map((tc, index) => {
            const isRunning = tc.status === 'running'
            const isError = Boolean(tc.is_error)
            const errorCode = isError ? extractErrorCode(tc.output) : null
            const label = TOOL_LABELS[tc.tool] || tc.tool

            return (
              <div
                key={tc.id || `${tc.tool}-${index}`}
                className={`rounded-xl border p-2.5 ${
                  isError
                    ? 'border-rose-200 bg-rose-50/40'
                    : 'border-slate-200/80 bg-stone-50/40'
                }`}
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <span className="flex h-4 w-4 items-center justify-center rounded-full bg-slate-200/80 text-[10px] font-bold text-slate-700">
                      {index + 1}
                    </span>
                    <code className="rounded-md bg-slate-900 px-2 py-0.5 text-[11px] font-semibold text-amber-300">
                      {label}
                    </code>
                    {errorCode && (
                      <span className="rounded-md bg-rose-100 px-1.5 py-0.5 text-[10px] font-bold text-rose-800">
                        {errorCode}
                      </span>
                    )}
                  </div>

                  <div className="flex items-center gap-1 text-[11px] font-semibold">
                    {isRunning ? (
                      <span className="inline-flex items-center gap-1 text-orange-600">
                        <Loader2 className="h-3 w-3 animate-spin" />
                        Running
                      </span>
                    ) : isError ? (
                      <span className="inline-flex items-center gap-1 text-rose-700">
                        <ShieldAlert className="h-3.5 w-3.5" />
                        Blocked
                      </span>
                    ) : (
                      <span className="inline-flex items-center gap-1 text-emerald-700">
                        <CheckCircle2 className="h-3.5 w-3.5" />
                        OK
                      </span>
                    )}
                  </div>
                </div>

                {tc.args && Object.keys(tc.args).length > 0 && (
                  <div className="mt-2">
                    <div className="text-[10px] font-semibold tracking-wide text-slate-500 uppercase">
                      Inputs
                    </div>
                    <pre className="mt-1 overflow-x-auto rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-[11px] text-slate-700">
                      {JSON.stringify(tc.args, null, 2)}
                    </pre>
                  </div>
                )}

                {!isRunning && (
                  <OutputPreview output={tc.output} isError={isError} />
                )}
              </div>
            )
          })}
        </div>
      )}
    </div>
  )
}
