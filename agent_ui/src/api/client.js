const API_BASE = import.meta.env.VITE_API_BASE || 'http://localhost:8000'
const TOKEN_STORAGE_KEY = 'articleagent_token'

export function getStoredToken() {
  return window.localStorage.getItem(TOKEN_STORAGE_KEY)
}

export function setStoredToken(token) {
  if (token) {
    window.localStorage.setItem(TOKEN_STORAGE_KEY, token)
  } else {
    window.localStorage.removeItem(TOKEN_STORAGE_KEY)
  }
}

export function getSessionStorageKey(userId) {
  return `articleagent_session_${userId}`
}

async function apiFetch(path, options = {}, onUnauthorized = null) {
  const token = getStoredToken()
  const headers = {
    ...(options.body ? { 'Content-Type': 'application/json' } : {}),
    ...(options.headers || {}),
  }
  if (token) {
    headers.Authorization = `Bearer ${token}`
  }

  const response = await fetch(`${API_BASE}${path}`, {
    ...options,
    headers,
  })

  if (response.status === 401 && onUnauthorized) {
    setStoredToken(null)
    onUnauthorized()
  }

  if (!response.ok) {
    const body = await response.json().catch(() => null)
    const detail = Array.isArray(body?.detail)
      ? body.detail.map((item) => item.msg || String(item)).join(', ')
      : body?.detail
    throw new Error(detail || `Request failed (${response.status})`)
  }

  return response
}

export async function registerUser({ email, username, password }) {
  const response = await apiFetch('/api/auth/register', {
    method: 'POST',
    body: JSON.stringify({ email, username, password }),
  })
  return response.json()
}

export async function loginUser({ email, password }) {
  const response = await apiFetch('/api/auth/login', {
    method: 'POST',
    body: JSON.stringify({ email, password }),
  })
  return response.json()
}

export async function fetchMe(onUnauthorized) {
  const response = await apiFetch('/api/auth/me', {}, onUnauthorized)
  return response.json()
}

export async function fetchSessions(onUnauthorized) {
  const response = await apiFetch('/api/chat/sessions', {}, onUnauthorized)
  return response.json()
}

export async function createChatSession(title = 'New chat', onUnauthorized) {
  const response = await apiFetch(
    '/api/chat/session',
    {
      method: 'POST',
      body: JSON.stringify({ title }),
    },
    onUnauthorized
  )
  return response.json()
}

export async function fetchSessionMessages(sessionId, onUnauthorized) {
  const response = await apiFetch(`/api/chat/sessions/${sessionId}/messages`, {}, onUnauthorized)
  return response.json()
}

export async function deleteChatSession(sessionId, onUnauthorized) {
  const response = await apiFetch(
    `/api/chat/sessions/${sessionId}`,
    { method: 'DELETE' },
    onUnauthorized
  )
  return response.json()
}

export async function fetchPublications(onUnauthorized) {
  const response = await apiFetch('/api/publications', {}, onUnauthorized)
  return response.json()
}

export async function createPublication({ name, slug, feedUrl }, onUnauthorized) {
  const response = await apiFetch(
    '/api/publications',
    {
      method: 'POST',
      body: JSON.stringify({
        name,
        slug,
        feed_url: feedUrl,
      }),
    },
    onUnauthorized
  )
  return response.json()
}

export async function deletePublication(publicationId, onUnauthorized) {
  const response = await apiFetch(
    `/api/publications/${publicationId}`,
    { method: 'DELETE' },
    onUnauthorized
  )
  return response.json()
}

export async function streamChat(
  { message, sessionId, signal },
  { onEvent, onUnauthorized }
) {
  const response = await apiFetch(
    '/api/chat',
    {
      method: 'POST',
      body: JSON.stringify({ message, session_id: sessionId || null }),
      signal,
    },
    onUnauthorized
  )

  const reader = response.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''

  const processFrame = (frame) => {
    const lines = frame.split('\n').filter((line) => line.startsWith('data:'))
    for (const line of lines) {
      const payload = line.slice(5).trim()
      if (!payload) continue
      const data = JSON.parse(payload)
      onEvent(data)
    }
  }

  while (true) {
    const { done, value } = await reader.read()
    buffer += decoder.decode(value || new Uint8Array(), { stream: !done }).replace(/\r\n/g, '\n')
    const frames = buffer.split('\n\n')
    buffer = frames.pop() || ''

    for (const frame of frames) {
      processFrame(frame)
    }
    if (done) {
      if (buffer.trim()) processFrame(buffer)
      break
    }
  }
}
