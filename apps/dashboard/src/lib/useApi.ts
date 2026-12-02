import { useCallback, useEffect, useRef, useState } from 'react'
import { api, ApiError } from '../api/client'
import { isDemo, NOT_IN_DEMO } from '../demo/mode'

interface State<T> {
  data: T | null
  error: string | null
  status: number | null // HTTP status of the last failure (404: the thing asked for does not exist)
  source: string | null // the path the data or the failure belongs to
  loading: boolean
}

// Keeps the previous data on screen while a new request is in flight and ignores late responses.
export function useApi<T>(path: string | null) {
  const [state, setState] = useState<State<T>>({ data: null, error: null, status: null, source: null, loading: path !== null })
  const latest = useRef(0)

  const load = useCallback(() => {
    if (path === null) return
    const id = ++latest.current
    setState((s) => ({ ...s, loading: true, error: null, status: null }))
    api
      .get<T>(path)
      .then((data) => {
        if (id === latest.current) setState({ data, error: null, status: null, source: path, loading: false })
      })
      .catch((e: unknown) => {
        if (id !== latest.current) return
        const message = e instanceof ApiError ? e.message : 'Could not reach the server'
        const status = e instanceof ApiError ? e.status : null
        // In the demo, an answer that was never recorded must not leave the previous one on screen.
        const stale = isDemo() && message === NOT_IN_DEMO
        setState((s) => ({ ...s, data: stale ? null : s.data, error: message, status, source: path, loading: false }))
      })
  }, [path])

  useEffect(load, [load])
  return { ...state, reload: load }
}
