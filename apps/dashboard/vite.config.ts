import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vitest/config'

// The config runs in Node; only this much of `process` is used (no @types/node in the project).
declare const process: { env: Record<string, string | undefined> }

// The public demo (`vite build --mode demo`): served from /njord/demo/ on GitHub Pages, reading
// recorded answers instead of the API, with "today" frozen at the day they were recorded.
function demoSettings(mode: string) {
  if (mode !== 'demo') return {}
  const today = process.env.VITE_DEMO_TODAY ?? ''
  if (!/^\d{4}-\d{2}-\d{2}$/.test(today)) throw new Error('A demo build needs VITE_DEMO_TODAY=YYYY-MM-DD (the day the answers were recorded)')
  return {
    base: '/njord/demo/',
    define: { 'import.meta.env.VITE_DEMO': JSON.stringify('1'), 'import.meta.env.VITE_DEMO_TODAY': JSON.stringify(today) },
  }
}

// Dev server and API proxy bind to localhost only.
export default defineConfig(({ mode }) => ({
  plugins: [react(), tailwindcss()],
  ...demoSettings(mode),
  server: {
    host: '127.0.0.1',
    port: 5173,
    strictPort: true,
    proxy: { '/api': 'http://127.0.0.1:8000' },
  },
  test: {
    environment: 'jsdom',
    setupFiles: ['./src/test-setup.ts'],
    globals: true,
    css: false,
  },
}))
