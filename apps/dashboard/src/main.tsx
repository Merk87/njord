import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
// Instrument Sans, self-hosted: the font files are bundled and served by Njord, never fetched from a CDN.
import '@fontsource-variable/instrument-sans'
import { BrowserRouter, HashRouter } from 'react-router-dom'
import App from './App'
import { AuthProvider } from './auth'
import { isDemo } from './demo/mode'
import './index.css'
import { ThemeProvider } from './theme'

// The demo lives on GitHub Pages, which only serves files: addresses go after a # so a reload or a
// shared link opens the same page.
const Router = isDemo() ? HashRouter : BrowserRouter

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <ThemeProvider>
      <AuthProvider>
        <Router>
          <App />
        </Router>
      </AuthProvider>
    </ThemeProvider>
  </StrictMode>,
)
