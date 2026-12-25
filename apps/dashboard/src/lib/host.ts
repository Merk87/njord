// The desktop app's own window. The app hands it a token (and only on Njord's own address); the
// backend's host-only routes need it, from this computer. In a browser there is none.
declare global {
  interface Window {
    __NJORD_HOST__?: { token: string }
  }
}

export const hostToken = (): string | null => (typeof window !== 'undefined' && window.__NJORD_HOST__?.token) || null
export const isHost = (): boolean => hostToken() !== null
