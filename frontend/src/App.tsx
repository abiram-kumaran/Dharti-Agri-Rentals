import React from 'react'
import { Routes, Route, Navigate, useLocation } from 'react-router-dom'
import { useAuth } from './lib/auth-context'
import type { UserRole } from './lib/api-types'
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
import EmployeesPage from './pages/staff/EmployeesPage'
import FleetPage from './pages/staff/FleetPage'
import FuelLogsPage from './pages/staff/FuelLogsPage'
import JobsPage from './pages/staff/JobsPage'
import ToolsPage from './pages/staff/ToolsPage'
import MaintenancePage from './pages/staff/MaintenancePage'
import MechanicNotificationsPage from './pages/staff/MechanicNotificationsPage'
import BillingPage from './pages/staff/BillingPage'
import MessagesPage from './pages/staff/MessagesPage'
import SettingsPage from './pages/staff/SettingsPage'
import SeasonPlannerPage from './pages/staff/SeasonPlannerPage'
import FairnessQueuePage from './pages/staff/FairnessQueuePage'
import ReplanPage from './pages/staff/ReplanPage'
import AreaLedgerPage from './pages/staff/AreaLedgerPage'
import OdooExportPage from './pages/staff/OdooExportPage'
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

function RequireRole({
  roles,
  children,
}: {
  roles: UserRole[]
  children: React.ReactElement
}) {
  const { user } = useAuth()
  if (!user || !roles.includes(user.role)) {
    return <ForbiddenPage embedded />
  }
  return children
}

function isRestrictedUser(status?: string): boolean {
  return status === 'SUSPENDED' || status === 'TERMINATED'
}

function roleHome(role?: UserRole, status?: string): string {
  if (isRestrictedUser(status)) {
    return role === 'OPERATOR' ? '/op/notifications' : '/app/notifications'
  }
  if (role === 'OPERATOR') return '/op'
  if (role === 'MECHANIC') return '/app/maintenance'
  if (role === 'OWNER' || role === 'MANAGER') return '/app'
  return '/queue'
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
  const isRestricted = isRestrictedUser(user.employment_status)

  if (isRestricted) {
    return (
      <Routes>
        <Route path="/login" element={<LoginPage />} />
        {isStaffRole && (
          <Route path="/app" element={<StaffLayout />}>
            <Route
              path="notifications"
              element={<MechanicNotificationsPage />}
            />
            <Route
              index
              element={<Navigate to="/app/notifications" replace />}
            />
            <Route
              path="*"
              element={<Navigate to="/app/notifications" replace />}
            />
          </Route>
        )}
        {isOperatorRole && (
          <Route path="/op" element={<OperatorLayout />}>
            <Route
              path="notifications"
              element={<MechanicNotificationsPage />}
            />
            <Route
              index
              element={<Navigate to="/op/notifications" replace />}
            />
            <Route
              path="*"
              element={<Navigate to="/op/notifications" replace />}
            />
          </Route>
        )}
        <Route
          path="*"
          element={
            <Navigate
              to={roleHome(user.role, user.employment_status)}
              replace
            />
          }
        />
      </Routes>
    )
  }

  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />

      <Route element={<PublicLayout />}>
        <Route path="/queue" element={<QueuePage />} />
      </Route>

      <Route
        path="/app"
        element={isStaffRole ? <StaffLayout /> : <ForbiddenPage />}
      >
        <Route
          index
          element={
            user.role === 'MECHANIC' ? (
              <Navigate to="/app/maintenance" replace />
            ) : (
              <RequireRole roles={['OWNER', 'MANAGER']}>
                <DashboardPage />
              </RequireRole>
            )
          }
        />
        <Route
          path="intake"
          element={
            <RequireRole roles={['OWNER', 'MANAGER']}>
              <IntakePage />
            </RequireRole>
          }
        />
        <Route
          path="bookings"
          element={
            <RequireRole roles={['OWNER', 'MANAGER']}>
              <BookingsPage />
            </RequireRole>
          }
        />
        <Route
          path="bookings/new"
          element={
            <RequireRole roles={['OWNER', 'MANAGER']}>
              <NewBookingPage />
            </RequireRole>
          }
        />
        <Route
          path="schedule"
          element={
            <RequireRole roles={['OWNER', 'MANAGER']}>
              <SchedulePage />
            </RequireRole>
          }
        />
        <Route
          path="farmers"
          element={
            <RequireRole roles={['OWNER', 'MANAGER']}>
              <FarmersPage />
            </RequireRole>
          }
        />
        <Route
          path="employees"
          element={
            <RequireRole roles={['OWNER', 'MANAGER']}>
              <EmployeesPage />
            </RequireRole>
          }
        />
        <Route
          path="fleet"
          element={
            <RequireRole roles={['OWNER', 'MANAGER', 'MECHANIC']}>
              <FleetPage />
            </RequireRole>
          }
        />
        <Route
          path="fuel"
          element={
            <RequireRole roles={['OWNER', 'MANAGER', 'MECHANIC']}>
              <FuelLogsPage />
            </RequireRole>
          }
        />
        <Route
          path="jobs"
          element={
            <RequireRole roles={['OWNER', 'MANAGER']}>
              <JobsPage />
            </RequireRole>
          }
        />
        <Route
          path="tools"
          element={
            <RequireRole roles={['OWNER', 'MANAGER', 'MECHANIC']}>
              <ToolsPage />
            </RequireRole>
          }
        />
        <Route
          path="maintenance"
          element={
            <RequireRole roles={['OWNER', 'MANAGER', 'MECHANIC']}>
              <MaintenancePage />
            </RequireRole>
          }
        />
        <Route
          path="notifications"
          element={
            <RequireRole roles={['OWNER', 'MANAGER', 'MECHANIC']}>
              <MechanicNotificationsPage />
            </RequireRole>
          }
        />
        <Route
          path="billing"
          element={
            <RequireRole roles={['OWNER', 'MANAGER']}>
              <BillingPage />
            </RequireRole>
          }
        />
        <Route
          path="messages"
          element={
            <RequireRole roles={['OWNER', 'MANAGER']}>
              <MessagesPage />
            </RequireRole>
          }
        />
        <Route
          path="settings"
          element={
            <RequireRole roles={['OWNER']}>
              <SettingsPage />
            </RequireRole>
          }
        />
        <Route
          path="planner"
          element={
            <RequireRole roles={['OWNER', 'MANAGER']}>
              <SeasonPlannerPage />
            </RequireRole>
          }
        />
        <Route
          path="fairness"
          element={
            <RequireRole roles={['OWNER', 'MANAGER']}>
              <FairnessQueuePage />
            </RequireRole>
          }
        />
        <Route
          path="replan"
          element={
            <RequireRole roles={['OWNER', 'MANAGER']}>
              <ReplanPage />
            </RequireRole>
          }
        />
        <Route
          path="area-ledger"
          element={
            <RequireRole roles={['OWNER', 'MANAGER']}>
              <AreaLedgerPage />
            </RequireRole>
          }
        />
        <Route
          path="odoo-export"
          element={
            <RequireRole roles={['OWNER', 'MANAGER']}>
              <OdooExportPage />
            </RequireRole>
          }
        />
      </Route>

      <Route
        path="/op"
        element={isOperatorRole ? <OperatorLayout /> : <ForbiddenPage />}
      >
        <Route index element={<OperatorDashboardPage />} />
        <Route path="notifications" element={<MechanicNotificationsPage />} />
      </Route>

      {!isStaffRole && <Route path="/app/*" element={<ForbiddenPage />} />}
      {!isOperatorRole && <Route path="/op/*" element={<ForbiddenPage />} />}

      <Route
        path="/"
        element={
          <Navigate to={roleHome(user.role, user.employment_status)} replace />
        }
      />
      <Route path="*" element={<NotFoundPage />} />
    </Routes>
  )
}
