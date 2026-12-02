import react from '@vitejs/plugin-react'
import { defineConfig } from 'vitest/config'

// The demo crawl (scripts/build_demo.sh): renders every page a visitor can reach against the demo
// backend and records its answers. Not part of `pnpm vitest run`.
export default defineConfig({
  plugins: [react()],
  test: {
    environment: 'jsdom',
    setupFiles: ['./src/test-setup.ts'],
    globals: true,
    css: false,
    include: ['demo/crawl.demo.tsx'],
    testTimeout: 60 * 60 * 1000,
    env: { VITE_DEMO_TODAY: process.env.VITE_DEMO_TODAY ?? '' },
  },
})
