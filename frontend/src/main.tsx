import React from 'react'
import ReactDOM from 'react-dom/client'
import { BrowserRouter } from 'react-router-dom'
import { QueryClientProvider } from '@tanstack/react-query'
import { Toaster } from 'sonner'

import App from './App'
import { queryClient } from './lib/query-client'
import { AuthProvider } from './lib/auth-context'
import './lib/i18n'
import './index.css'

// PWA registration (production builds only)
if ('serviceWorker' in navigator && import.meta.env.MODE === 'production') {
  window.addEventListener('load', () => {
    navigator.serviceWorker.register('/sw.js', { scope: '/' }).catch(() => {
      // Service worker registration optional when not served over HTTPS/localhost
    })
  })
}

async function initApp() {
  if (import.meta.env.VITE_USE_MOCKS === '1') {
    try {
      const { worker } = await import('./lib/mock-api')
      await worker.start({ onUnhandledRequest: 'bypass' })
    } catch {
      // Continue with real API if MSW cannot start
    }
  }

  ReactDOM.createRoot(document.getElementById('root')!).render(
    <React.StrictMode>
      <QueryClientProvider client={queryClient}>
        <AuthProvider>
          <BrowserRouter>
            <App />
            <Toaster position="bottom-right" richColors />
          </BrowserRouter>
        </AuthProvider>
      </QueryClientProvider>
    </React.StrictMode>,
  )
}

void initApp()
