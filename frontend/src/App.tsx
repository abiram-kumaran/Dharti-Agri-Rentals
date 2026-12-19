import { Routes, Route, Navigate } from 'react-router-dom'
import { useAuth } from './lib/auth-context'
import LoginPage from './pages/auth/LoginPage'
import NotFoundPage from './pages/NotFoundPage'
import StaffLayout from './layouts/StaffLayout'
import OperatorLayout from './layouts/OperatorLayout'
import PublicLayout from './layouts/PublicLayout'
import DashboardPage from './pages/staff/DashboardPage'
import QueuePage from './pages/public/QueuePage'

export default function App() {
  console.log('[App] Rendering')
  const { isAuthenticated, isLoading, user } = useAuth()

  console.log(`[App] State: loading=${isLoading}, auth=${isAuthenticated}, role=${user?.role}`)

  if (isLoading) {
    console.log('[App] Showing loading spinner')
    return (
      <div className="flex items-center justify-center h-screen bg-background">
        <div className="text-center">
          <div className="animate-spin rounded-full h-12 w-12 border-b-2 border-primary mx-auto mb-4" />
          <p className="text-muted-foreground">Authenticating...</p>
        </div>
      </div>
    )
  }

  console.log('[App] Auth loading complete, rendering routes')

  // Not authenticated
  if (!isAuthenticated) {
    console.log('[App] User not authenticated, showing login routes')
    return (
      <Routes>
        <Route path="/login" element={<LoginPage />} />
        <Route element={<PublicLayout />}>
          <Route path="/queue" element={<QueuePage />} />
        </Route>
        <Route path="*" element={<Navigate to="/login" replace />} />
      </Routes>
    )
  }

  // Authenticated
  console.log('[App] User authenticated as', user?.role, 'rendering role-based routes')
  const isStaffRole = user?.role === 'OWNER' || user?.role === 'MANAGER' || user?.role === 'MECHANIC'
  const isOperatorRole = user?.role === 'OPERATOR'

  return (
    <Routes>
      {isStaffRole && (
        <>
          <Route path="/app" element={<StaffLayout />}>
            <Route index element={<DashboardPage />} />
          </Route>
        </>
      )}

      {isOperatorRole && (
        <>
          <Route path="/op" element={<OperatorLayout />}>
            <Route index element={<div className="p-6 text-center">Operator Dashboard (TODO)</div>} />
          </Route>
        </>
      )}

      <Route element={<PublicLayout />}>
        <Route path="/queue" element={<QueuePage />} />
      </Route>

      <Route
        path="/"
        element={
          isStaffRole ? (
            <Navigate to="/app" replace />
          ) : isOperatorRole ? (
            <Navigate to="/op" replace />
          ) : (
            <Navigate to="/login" replace />
          )
        }
      />

      <Route path="*" element={<NotFoundPage />} />
    </Routes>
  )
}
