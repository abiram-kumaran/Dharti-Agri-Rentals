import React from 'react'
import ReactDOM from 'react-dom/client'
import { BrowserRouter } from 'react-router-dom'
import { QueryClientProvider } from '@tanstack/react-query'

import App from './App'
import { queryClient } from './lib/query-client'
import { AuthProvider } from './lib/auth-context'
import './lib/i18n'
import './index.css'

console.log('[App] Starting initialization...')

// PWA registration
if ('serviceWorker' in navigator && import.meta.env.MODE === 'production') {
  window.addEventListener('load', () => {
    navigator.serviceWorker.register('/sw.js', { scope: '/' })
  })
}

// Initialize MSW mocks for development (only if enabled)
async function initApp() {
  if (import.meta.env.VITE_USE_MOCKS === '1') {
    try {
      console.log('[MSW] Starting initialization...')
      const { worker } = await import('./lib/mock-api')
      console.log('[MSW] Worker imported, calling start()...')
      await worker.start({ onUnhandledRequest: 'bypass' })
      console.log('[MSW] ✓ Mocks initialized successfully')
    } catch (error) {
      console.error('[MSW] ✗ Failed to initialize:', error)
      // Continue anyway - MSW is optional
    }
  } else {
    console.log('[MSW] Disabled (VITE_USE_MOCKS=0)')
  }

  console.log('[App] Rendering React app...')
  ReactDOM.createRoot(document.getElementById('root')!).render(
    <React.StrictMode>
      <QueryClientProvider client={queryClient}>
        <AuthProvider>
          <BrowserRouter>
            <App />
          </BrowserRouter>
        </AuthProvider>
      </QueryClientProvider>
    </React.StrictMode>,
  )
  console.log('[App] ✓ React app rendered')
}

initApp().catch((err) => {
  console.error('[App] ✗ Failed to initialize:', err)
})
