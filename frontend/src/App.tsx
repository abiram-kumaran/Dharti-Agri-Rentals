import { Routes, Route, Navigate, useLocation } from 'react-router-dom'
import { useAuth } from './lib/auth-context'
import LoginPage from './pages/auth/LoginPage'
import NotFoundPage from './pages/NotFoundPage'
import ForbiddenPage from './pages/ForbiddenPage'
import StaffLayout from './layouts/StaffLayout'
import OperatorLayout from './layouts/OperatorLayout'
import PublicLayout from './layouts/PublicLayout'
import DashboardPage from './pages/staff/DashboardPage'
import IntakePage from './pages/staff/IntakePage'
import BookingsPage from './pages/staff/BookingsPage'
import NewBookingPage from './pages/staff/NewBookingPage'
import SchedulePage from './pages/staff/SchedulePage'
import FarmersPage from './pages/staff/FarmersPage'
import FleetPage from './pages/staff/FleetPage'
import JobsPage from './pages/staff/JobsPage'
import ToolsPage from './pages/staff/ToolsPage'
import MaintenancePage from './pages/staff/MaintenancePage'
import BillingPage from './pages/staff/BillingPage'
import MessagesPage from './pages/staff/MessagesPage'
import SettingsPage from './pages/staff/SettingsPage'
import OperatorDashboardPage from './pages/operator/OperatorDashboardPage'
import QueuePage from './pages/public/QueuePage'

function RedirectToLogin() {
  const location = useLocation()
  const next = `${location.pathname}${location.search}`
  const target =
    next && next !== '/' && !next.startsWith('/login')
      ? `/login?next=${encodeURIComponent(next)}`
      : '/login'
  return <Navigate to={target} replace />
}

export default function App() {
  const { isAuthenticated, isInitializing, user } = useAuth()

  if (isInitializing) {
    return (
      <div className="flex items-center justify-center h-screen bg-background">
        <div className="text-center">
          <div className="animate-spin rounded-full h-12 w-12 border-b-2 border-primary mx-auto mb-4" />
          <p className="text-muted-foreground">Authenticating...</p>
        </div>
      </div>
    )
  }

  if (!isAuthenticated || !user) {
    return (
      <Routes>
        <Route path="/login" element={<LoginPage />} />
        <Route element={<PublicLayout />}>
          <Route path="/queue" element={<QueuePage />} />
        </Route>
        <Route path="/" element={<Navigate to="/login" replace />} />
        <Route path="*" element={<RedirectToLogin />} />
      </Routes>
    )
  }

  const isStaffRole =
    user.role === 'OWNER' || user.role === 'MANAGER' || user.role === 'MECHANIC'
  const isOperatorRole = user.role === 'OPERATOR'

  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />

      <Route element={<PublicLayout />}>
        <Route path="/queue" element={<QueuePage />} />
      </Route>

      <Route path="/app" element={isStaffRole ? <StaffLayout /> : <ForbiddenPage />}>
        <Route index element={<DashboardPage />} />
        <Route path="intake" element={<IntakePage />} />
        <Route path="bookings" element={<BookingsPage />} />
        <Route path="bookings/new" element={<NewBookingPage />} />
        <Route path="schedule" element={<SchedulePage />} />
        <Route path="farmers" element={<FarmersPage />} />
        <Route path="fleet" element={<FleetPage />} />
        <Route path="jobs" element={<JobsPage />} />
        <Route path="tools" element={<ToolsPage />} />
        <Route path="maintenance" element={<MaintenancePage />} />
        <Route path="billing" element={<BillingPage />} />
        <Route path="messages" element={<MessagesPage />} />
        <Route path="settings" element={<SettingsPage />} />
      </Route>

      <Route path="/op" element={isOperatorRole ? <OperatorLayout /> : <ForbiddenPage />}>
        <Route index element={<OperatorDashboardPage />} />
      </Route>

      {!isStaffRole && <Route path="/app/*" element={<ForbiddenPage />} />}
      {!isOperatorRole && <Route path="/op/*" element={<ForbiddenPage />} />}

      <Route
        path="/"
        element={
          isStaffRole ? (
            <Navigate to="/app" replace />
          ) : isOperatorRole ? (
            <Navigate to="/op" replace />
          ) : (
            <Navigate to="/queue" replace />
          )
        }
      />

      <Route path="*" element={<NotFoundPage />} />
    </Routes>
  )
}
