import { isDemo, NOT_IN_DEMO, NOTHING_SAVED } from '../demo/mode'
import { demoAnswer } from '../demo/store'
import { hostToken } from '../lib/host'

export class ApiError extends Error {
  status: number
  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

let csrfToken: string | null = null
let onUnauthorized: (() => void) | null = null

export const setCsrfToken = (token: string | null) => {
  csrfToken = token
}
export const setUnauthorizedHandler = (handler: (() => void) | null) => {
  onUnauthorized = handler
}

function messageFrom(body: unknown, status: number): string {
  const detail = (body as { detail?: unknown } | null)?.detail
  if (typeof detail === 'string') return detail
  if (Array.isArray(detail)) {
    return detail.map((d) => (d as { msg?: string }).msg ?? 'Invalid value').join('; ')
  }
  return `Request failed (${status})`
}

// What to show for a failed request: the server's own message, or the fallback.
export const errorText = (e: unknown, fallback = 'Could not reach the server') => (e instanceof ApiError ? e.message : fallback)

// The demo build answers from recorded files and saves nothing.
async function demoRequest<T>(method: string, path: string): Promise<T> {
  if (method !== 'GET') throw new ApiError(403, NOTHING_SAVED)
  const answer = await demoAnswer(path)
  if (!answer) throw new ApiError(404, NOT_IN_DEMO)
  if (answer.status === 204) return undefined as T
  if (answer.status >= 400) throw new ApiError(answer.status, messageFrom(answer.body, answer.status))
  return answer.body as T
}

// Requests still out, and whether they have been out long enough to say so (the activity bar).
// A quick request never turns `slow`, so nothing flashes.
const SLOW_MS = 300
let inFlight = 0
let slow = false
let slowTimer: ReturnType<typeof setTimeout> | null = null
const listeners = new Set<() => void>()
const setSlow = (on: boolean) => {
  if (slow === on) return
  slow = on
  listeners.forEach((l) => l())
}
export const activity = {
  subscribe(listener: () => void) {
    listeners.add(listener)
    return () => {
      listeners.delete(listener)
    }
  },
  slow: () => slow,
}

async function request<T>(method: string, path: string, body?: unknown, form?: FormData): Promise<T> {
  if (inFlight++ === 0) slowTimer = setTimeout(() => setSlow(true), SLOW_MS)
  try {
    return await send<T>(method, path, body, form)
  } finally {
    if (--inFlight === 0) {
      if (slowTimer) clearTimeout(slowTimer)
      slowTimer = null
      setSlow(false)
    }
  }
}

async function send<T>(method: string, path: string, body?: unknown, form?: FormData): Promise<T> {
  if (isDemo()) return demoRequest<T>(method, path)
  const headers = new Headers()
  const init: RequestInit = { method, headers, credentials: 'same-origin' }
  if (method !== 'GET') {
    if (csrfToken) headers.set('X-CSRF-Token', csrfToken)
  }
  // The app's token goes only to the routes that need it.
  const host = path.startsWith('/host/') ? hostToken() : null
  if (host) headers.set('X-Njord-Host', host)
  if (form) {
    init.body = form // the browser sets the multipart boundary
  } else if (body !== undefined) {
    headers.set('Content-Type', 'application/json')
    init.body = JSON.stringify(body)
  }
  const response = await fetch(`/api${path}`, init)
  if (response.status === 204) return undefined as T
  const text = await response.text()
  let parsed: unknown = null
  try {
    parsed = text ? JSON.parse(text) : null
  } catch {
    parsed = null
  }
  if (!response.ok) {
    if (response.status === 401) onUnauthorized?.()
    throw new ApiError(response.status, messageFrom(parsed, response.status))
  }
  return parsed as T
}

export const api = {
  get: <T>(path: string) => request<T>('GET', path),
  post: <T>(path: string, body?: unknown) => request<T>('POST', path, body),
  put: <T>(path: string, body?: unknown) => request<T>('PUT', path, body),
  delete: <T = void>(path: string) => request<T>('DELETE', path),
  // One file, plus any text fields that travel with it (a CSV's columns as JSON text, a bank's name).
  upload: <T>(path: string, file: File, fields: Record<string, string> = {}) => {
    const form = new FormData()
    form.append('file', file)
    Object.entries(fields).forEach(([k, v]) => form.append(k, v))
    return request<T>('POST', path, undefined, form)
  },
  uploadMany: <T>(path: string, files: File[], fields: Record<string, string> = {}) => {
    const form = new FormData()
    files.forEach((f) => form.append('files', f))
    Object.entries(fields).forEach(([k, v]) => form.append(k, v))
    return request<T>('POST', path, undefined, form)
  },
}
