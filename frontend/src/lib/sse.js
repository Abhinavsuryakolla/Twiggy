import { API_BASE_URL, ApiError, getStoredToken } from './api'

async function parseErrorResponse(response) {
  let parsed = null
  try {
    const text = await response.text()
    if (text) {
      try {
        parsed = JSON.parse(text)
      } catch {
        parsed = { message: text }
      }
    }
  } catch {
    parsed = null
  }

  return new ApiError(
    parsed?.message ||
      (typeof parsed?.detail === 'string' ? parsed.detail : null) ||
      `Streaming request failed with status ${response.status}`,
    {
      status: response.status,
      error_code:
        parsed?.error_code ||
        (response.status === 401 ? 'UNAUTHORIZED' : 'SSE_HTTP_ERROR'),
      details: parsed?.details ?? null,
    },
  )
}

function parseSseFrames(rawBuffer, onEvent) {
  const normalized = rawBuffer.replace(/\r\n/g, '\n')
  const parts = normalized.split('\n\n')
  const remainder = parts.pop() ?? ''

  for (const frame of parts) {
    const lines = frame.split('\n')
    const dataLines = []
    for (const line of lines) {
      if (!line || line.startsWith(':')) continue
      if (line.startsWith('data:')) {
        dataLines.push(line.slice(5).trimStart())
      }
    }
    if (dataLines.length === 0) continue

    const jsonText = dataLines.join('\n').trim()
    if (!jsonText) continue

    try {
      const payload = JSON.parse(jsonText)
      onEvent?.(payload)
    } catch {
      // Ignore malformed JSON frames rather than aborting stream
    }
  }

  return remainder
}

async function streamSSE(path, fetchOptions, { token, onEvent, onError, signal } = {}) {
  const normalizedPath = path.startsWith('/') ? path : `/${path}`
  const activeToken = token ?? getStoredToken()

  const headers = new Headers(fetchOptions.headers || {})
  headers.set('Accept', 'text/event-stream')
  if (activeToken && !headers.has('Authorization')) {
    headers.set('Authorization', `Bearer ${activeToken}`)
  }

  try {
    const response = await fetch(`${API_BASE_URL}${normalizedPath}`, {
      ...fetchOptions,
      headers,
      signal,
    })

    if (!response.ok) {
      throw await parseErrorResponse(response)
    }

    if (!response.body) {
      throw new ApiError('ReadableStream is not supported by this browser.', {
        status: 500,
        error_code: 'STREAM_UNSUPPORTED',
      })
    }

    const reader = response.body.getReader()
    const decoder = new TextDecoder('utf-8')
    let buffer = ''

    while (true) {
      const { value, done } = await reader.read()
      if (done) break
      buffer += decoder.decode(value, { stream: true })
      buffer = parseSseFrames(buffer, onEvent)
    }

    buffer += decoder.decode()
    if (buffer.trim()) {
      parseSseFrames(`${buffer}\n\n`, onEvent)
    }

    return { aborted: false }
  } catch (err) {
    if (signal?.aborted || err?.name === 'AbortError') {
      return { aborted: true }
    }
    if (onError) {
      onError(err)
      return { aborted: false, error: err }
    }
    throw err
  }
}

export function streamPostSSE(path, body, token, handlers = {}) {
  return streamSSE(
    path,
    {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body ?? {}),
    },
    { token, ...handlers },
  )
}

export function streamGetSSE(path, token, handlers = {}) {
  return streamSSE(
    path,
    {
      method: 'GET',
    },
    { token, ...handlers },
  )
}
