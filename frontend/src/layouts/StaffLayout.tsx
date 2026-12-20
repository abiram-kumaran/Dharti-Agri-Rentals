import { Outlet, useNavigate, Link } from 'react-router-dom'
import { useAuth } from '@/lib/auth-context'
import StaffNavigation from '@/components/navigation/StaffNavigation'

export default function StaffLayout() {
  const { user, logout } = useAuth()
  const navigate = useNavigate()

  const handleLogout = () => {
    logout()
    navigate('/login', { replace: true })
  }

  const isRestricted =
    user?.employment_status === 'SUSPENDED' ||
    user?.employment_status === 'TERMINATED'
  const isTerminated = user?.employment_status === 'TERMINATED'

  return (
    <div className="flex h-screen bg-background overflow-hidden">
      <aside className="hidden lg:flex lg:w-20 bg-primary flex-col border-r border-border flex-shrink-0">
        <StaffNavigation />
      </aside>

      <div className="flex-1 flex flex-col min-w-0 overflow-hidden">
        <header className="bg-white border-b border-border px-4 md:px-6 py-3 flex justify-between items-center shadow-soft flex-shrink-0 gap-3">
          <div className="min-w-0">
            <h1 className="text-xl md:text-2xl font-display text-primary truncate">
              धर्ती कृषि किराया · Dharti
            </h1>
            <p className="text-xs text-muted-foreground truncate">
              {user?.name} · {user?.role}
              {isRestricted ? ` · ${user?.employment_status}` : ''}
            </p>
          </div>
          <div className="flex items-center gap-2 flex-shrink-0">
            {!isRestricted && (
              <Link
                to="/queue"
                className="hidden sm:inline-flex px-3 py-1.5 rounded-lg border border-border text-xs font-medium text-foreground hover:bg-secondary/60"
              >
                Public Queue
              </Link>
            )}
            <button
              type="button"
              onClick={handleLogout}
              className="px-3 md:px-4 py-1.5 md:py-2 rounded-lg bg-muted text-foreground hover:bg-muted/80 text-xs md:text-sm font-medium transition-colors"
            >
              Logout
            </button>
          </div>
        </header>

        <main className="flex-1 overflow-y-auto overflow-x-hidden p-4 md:p-6 pb-24 lg:pb-6">
          {isRestricted && (
            <div
              className={`mb-4 rounded-xl border px-4 py-3 text-sm ${
                isTerminated
                  ? 'border-red-300 bg-red-50 text-red-900'
                  : 'border-amber-300 bg-amber-50 text-amber-900'
              }`}
            >
              <strong>
                {isTerminated ? 'Account Terminated:' : 'Account Suspended:'}
              </strong>{' '}
              {user?.status_reason ||
                'Only your Notifications tab is accessible until reinstated.'}{' '}
              <span className="opacity-80">
                All other tabs are locked until you are reactivated.
              </span>
            </div>
          )}
          <Outlet />
        </main>

        <div className="lg:hidden fixed bottom-0 left-0 right-0 bg-white border-t border-border z-30">
          <StaffNavigation mobile />
        </div>
      </div>
    </div>
  )
}
