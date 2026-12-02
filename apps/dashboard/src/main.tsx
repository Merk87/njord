import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
// Instrument Sans, self-hosted: the font files are bundled and served by Njord, never fetched from a CDN.
import '@fontsource-variable/instrument-sans'
import { BrowserRouter } from 'react-router-dom'
import App from './App'
import { AuthProvider } from './auth'
import './index.css'
import { ThemeProvider } from './theme'

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <ThemeProvider>
      <AuthProvider>
        <BrowserRouter>
          <App />
        </BrowserRouter>
      </AuthProvider>
    </ThemeProvider>
  </StrictMode>,
)
