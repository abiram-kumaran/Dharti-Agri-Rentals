import { Link, Outlet, useLocation, useNavigate } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { Bell, Briefcase, LogOut } from 'lucide-react'
import { apiJson } from '@/lib/api-client'
import { useAuth } from '@/lib/auth-context'

export default function OperatorLayout() {
  const { user, logout } = useAuth()
  const location = useLocation()
  const navigate = useNavigate()

  const { data: badge } = useQuery({
    queryKey: ['notifications-badge', user?.id],
    queryFn: () =>
      apiJson<{ unread_count: number }>(
        '/api/v1/notifications/me?status=PENDING'
      ),
    enabled: user?.role === 'OPERATOR',
    refetchInterval: 15_000,
  })
  const unread = badge?.unread_count ?? 0

  const handleLogout = () => {
    logout()
    navigate('/login', { replace: true })
  }

  const onNotifs = location.pathname.startsWith('/op/notifications')
  const isRestricted =
    user?.employment_status === 'SUSPENDED' ||
    user?.employment_status === 'TERMINATED'
  const isTerminated = user?.employment_status === 'TERMINATED'

  return (
    <div className="flex flex-col h-screen bg-background">
      {/* Hush-style midnight header */}
      <header className="bg-primary text-primary-foreground px-4 pt-5 pb-4">
        <div className="max-w-2xl mx-auto flex items-center justify-between gap-3">
          <div>
            <h1 className="text-2xl font-display italic">
              नमस्ते, {user?.name?.split(' ')[0]}
            </h1>
            <p className="text-xs opacity-90">
              {isRestricted
                ? `Account ${user?.employment_status?.toLowerCase()} — alerts only`
                : 'आपका काम शुरू करें'}
            </p>
          </div>
          <div className="flex items-center gap-2">
            {!isRestricted && (
              <Link
                to="/op"
                className={`inline-flex items-center gap-1.5 rounded-full px-3 py-1.5 text-xs font-semibold transition-colors ${
                  !onNotifs
                    ? 'bg-primary-foreground text-primary'
                    : 'text-primary-foreground/85 hover:bg-white/10'
                }`}
              >
                <Briefcase size={14} /> Jobs
              </Link>
            )}
            <Link
              to="/op/notifications"
              className={`relative inline-flex items-center gap-1.5 rounded-full px-3 py-1.5 text-xs font-semibold transition-colors ${
                onNotifs || isRestricted
                  ? 'bg-primary-foreground text-primary'
                  : 'text-primary-foreground/85 hover:bg-white/10'
              }`}
            >
              <Bell size={14} /> Alerts
              {unread > 0 && (
                <span className="min-w-[16px] h-4 px-1 rounded-full bg-red-500 text-[10px] font-bold text-white flex items-center justify-center">
                  {unread > 9 ? '9+' : unread}
                </span>
              )}
            </Link>
            <button
              type="button"
              onClick={handleLogout}
              title="Logout"
              aria-label="Logout"
              className="inline-flex items-center justify-center w-8 h-8 rounded-full text-primary-foreground/85 hover:bg-white/10"
            >
              <LogOut size={15} />
            </button>
          </div>
        </div>
      </header>

      {/* Rounded sheet content */}
      <main className="flex-1 overflow-auto px-4 py-6 max-w-2xl mx-auto w-full space-y-4">
        {isRestricted && (
          <div
            className={`rounded-2xl border px-4 py-3 text-sm ${
              isTerminated
                ? 'border-red-300 bg-red-50 text-red-900'
                : 'border-amber-300 bg-amber-50 text-amber-900'
            }`}
          >
            <strong>
              {isTerminated ? 'Account Terminated:' : 'Account Suspended:'}
            </strong>{' '}
            {user?.status_reason ||
              'Only your Alerts tab is accessible until reinstated.'}{' '}
            <span className="opacity-80">
              Job features are locked until you are reactivated.
            </span>
          </div>
        )}
        <div className="rounded-3xl bg-white p-6 shadow-md">
          <Outlet />
        </div>
      </main>
    </div>
  )
}
