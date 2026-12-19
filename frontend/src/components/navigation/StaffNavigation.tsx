import { Link, useLocation } from 'react-router-dom'
import {
  LayoutDashboard,
  Inbox,
  BookOpen,
  Calendar,
  Users,
  Truck,
  Zap,
  SprayCan,
  Wrench,
  DollarSign,
  MessageSquare,
  Settings,
  LogOut,
} from 'lucide-react'
import { useAuth } from '@/lib/auth-context'

const navItems = [
  { path: '/app', icon: LayoutDashboard, label: 'Dashboard', exact: true },
  { path: '/app/intake', icon: Inbox, label: 'Intake' },
  { path: '/app/bookings', icon: BookOpen, label: 'Bookings' },
  { path: '/app/schedule', icon: Calendar, label: 'Schedule' },
  { path: '/app/farmers', icon: Users, label: 'Farmers' },
  { path: '/app/fleet', icon: Truck, label: 'Fleet' },
  { path: '/app/jobs', icon: Zap, label: 'Jobs' },
  { path: '/app/tools', icon: SprayCan, label: 'Tools' },
  { path: '/app/maintenance', icon: Wrench, label: 'Maintenance' },
  { path: '/app/billing', icon: DollarSign, label: 'Billing' },
  { path: '/app/messages', icon: MessageSquare, label: 'Messages' },
  { path: '/app/settings', icon: Settings, label: 'Settings', ownerOnly: true },
]

export default function StaffNavigation({ mobile = false }: { mobile?: boolean }) {
  const location = useLocation()
  const { logout, user } = useAuth()

  const visibleItems = navItems.filter((item) => !item.ownerOnly || user?.role === 'OWNER')

  const isItemActive = (path: string, exact?: boolean) =>
    exact ? location.pathname === path : location.pathname.startsWith(path)

  if (mobile) {
    return (
      <nav aria-label="Primary mobile navigation" className="flex overflow-x-auto px-2 py-2 gap-1">
        {visibleItems.map((item) => {
          const isActive = isItemActive(item.path, item.exact)
          const Icon = item.icon
          return (
            <Link
              key={item.path}
              to={item.path}
              className={`flex-shrink-0 flex flex-col items-center gap-0.5 px-3 py-1.5 rounded-lg transition-colors min-w-[56px] ${
                isActive
                  ? 'bg-primary text-primary-foreground'
                  : 'text-muted-foreground hover:bg-muted'
              }`}
              title={item.label}
            >
              <Icon size={18} />
              <span className="text-[10px] leading-tight">{item.label}</span>
            </Link>
          )
        })}
        <button
          type="button"
          onClick={logout}
          className="flex-shrink-0 flex flex-col items-center gap-0.5 px-3 py-1.5 rounded-lg text-muted-foreground hover:bg-muted transition-colors min-w-[56px]"
          title="Logout"
        >
          <LogOut size={18} />
          <span className="text-[10px] leading-tight">Logout</span>
        </button>
      </nav>
    )
  }

  return (
    <nav aria-label="Primary sidebar navigation" className="flex flex-col items-center py-4 gap-1.5 h-full overflow-y-auto">
      {visibleItems.map((item) => {
        const isActive = isItemActive(item.path, item.exact)
        const Icon = item.icon
        return (
          <Link
            key={item.path}
            to={item.path}
            className={`w-12 h-11 rounded-xl flex items-center justify-center transition-colors flex-shrink-0 ${
              isActive
                ? 'bg-primary-foreground text-primary shadow-sm'
                : 'text-primary-foreground/85 hover:bg-white/10'
            }`}
            title={item.label}
            aria-label={item.label}
          >
            <Icon size={20} />
          </Link>
        )
      })}

      <div className="flex-1 min-h-[16px]" />

      <button
        type="button"
        onClick={logout}
        className="w-12 h-11 rounded-xl flex items-center justify-center text-primary-foreground/85 hover:bg-white/10 transition-colors flex-shrink-0"
        title="Logout"
        aria-label="Logout"
      >
        <LogOut size={20} />
      </button>
    </nav>
  )
}
