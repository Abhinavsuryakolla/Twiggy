const RAW_BASE_URL =
  import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000'

export const API_BASE_URL = RAW_BASE_URL.replace(/\/+$/, '')
export const TOKEN_STORAGE_KEY = 'twiggy_genie_token'

export class ApiError extends Error {
  constructor(message, { status = 500, error_code = 'API_ERROR', details = null } = {}) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.error_code = error_code
    this.details = details
  }
}

export function getStoredToken() {
  try {
    return window.localStorage.getItem(TOKEN_STORAGE_KEY)
  } catch {
    return null
  }
}

export function setStoredToken(token) {
  try {
    if (token) {
      window.localStorage.setItem(TOKEN_STORAGE_KEY, token)
    } else {
      window.localStorage.removeItem(TOKEN_STORAGE_KEY)
    }
  } catch {
    // Ignore storage quota or private-mode errors gracefully
  }
}

function extractFastApiValidationMessage(detail) {
  if (typeof detail === 'string') return detail
  if (Array.isArray(detail) && detail.length > 0) {
    return detail
      .map((entry) => {
        const loc = Array.isArray(entry.loc)
          ? entry.loc.filter((part) => part !== 'body').join('.')
          : ''
        return loc ? `${loc}: ${entry.msg}` : entry.msg
      })
      .join('; ')
  }
  return 'Request failed.'
}

export async function apiFetch(path, options = {}) {
  const {
    method = 'GET',
    body,
    headers: customHeaders = {},
    token: explicitToken,
    auth = true,
    signal,
  } = options

  const headers = new Headers(customHeaders)
  if (body !== undefined && !(body instanceof FormData) && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json')
  }

  if (auth) {
    const activeToken = explicitToken ?? getStoredToken()
    if (activeToken && !headers.has('Authorization')) {
      headers.set('Authorization', `Bearer ${activeToken}`)
    }
  }

  const normalizedPath = path.startsWith('/') ? path : `/${path}`
  const response = await fetch(`${API_BASE_URL}${normalizedPath}`, {
    method,
    headers,
    body:
      body === undefined
        ? undefined
        : body instanceof FormData || typeof body === 'string'
          ? body
          : JSON.stringify(body),
    signal,
  })

  let parsed = null
  const contentType = response.headers.get('content-type') || ''
  if (response.status !== 204) {
    const rawText = await response.text()
    if (rawText) {
      if (contentType.includes('application/json') || rawText.trim().startsWith('{') || rawText.trim().startsWith('[')) {
        try {
          parsed = JSON.parse(rawText)
        } catch {
          parsed = { message: rawText }
        }
      } else {
        parsed = { message: rawText }
      }
    }
  }

  if (!response.ok) {
    const errorCode =
      parsed?.error_code ||
      (response.status === 401
        ? 'UNAUTHORIZED'
        : response.status === 422
          ? 'VALIDATION_ERROR'
          : 'HTTP_ERROR')
    const message =
      parsed?.message ||
      (parsed?.detail ? extractFastApiValidationMessage(parsed.detail) : null) ||
      `Request failed with status ${response.status}`

    throw new ApiError(message, {
      status: response.status,
      error_code: errorCode,
      details: parsed?.details ?? null,
    })
  }

  return parsed
}

// --- Auth & Profile ---

export function signup(payload) {
  return apiFetch('/api/auth/signup', {
    method: 'POST',
    body: payload,
    auth: false,
  })
}

export function login(payload) {
  return apiFetch('/api/auth/login', {
    method: 'POST',
    body: payload,
    auth: false,
  })
}

export function getProfile(tokenOverride) {
  return apiFetch('/api/profile', {
    method: 'GET',
    token: tokenOverride,
  })
}

export function updateProfile(payload) {
  return apiFetch('/api/profile', {
    method: 'PATCH',
    body: payload,
  })
}

export function createEvalToken(payload) {
  return apiFetch('/api/eval/token', {
    method: 'POST',
    body: payload,
    auth: false,
  })
}

// --- Cart ---

export function getCart() {
  return apiFetch('/api/cart')
}

export function updateCartItem(dishId, quantity) {
  return apiFetch(`/api/cart/items/${encodeURIComponent(dishId)}`, {
    method: 'PATCH',
    body: { quantity },
  })
}

export function removeCartItem(dishId) {
  return apiFetch(`/api/cart/items/${encodeURIComponent(dishId)}`, {
    method: 'DELETE',
  })
}

export function clearCart() {
  return apiFetch('/api/cart', {
    method: 'DELETE',
  })
}

// --- Orders ---

export function listOrders(limit = 20) {
  return apiFetch(`/api/orders?limit=${encodeURIComponent(limit)}`)
}

export function trackOrder(orderId) {
  return apiFetch(`/api/orders/${encodeURIComponent(orderId)}`)
}

export function cancelOrder(orderId) {
  return apiFetch(`/api/orders/${encodeURIComponent(orderId)}/cancel`, {
    method: 'POST',
  })
}

// --- Chat Sessions ---

export function listChatSessions(limit = 20) {
  return apiFetch(`/api/chat/sessions?limit=${encodeURIComponent(limit)}`)
}

export function getChatSession(sessionId) {
  return apiFetch(`/api/chat/sessions/${encodeURIComponent(sessionId)}`)
}

export function deleteChatSession(sessionId) {
  return apiFetch(`/api/chat/sessions/${encodeURIComponent(sessionId)}`, {
    method: 'DELETE',
  })
}
