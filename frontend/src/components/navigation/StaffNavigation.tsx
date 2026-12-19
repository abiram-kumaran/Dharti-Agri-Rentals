import { Link, useLocation } from 'react-router-dom'
import {
  LayoutDashboard,
  Inbox,
  BookOpen,
  Calendar,
  Users,
  Truck,
  Zap,
  Wrench,
  DollarSign,
  MessageSquare,
  Settings,
  LogOut,
} from 'lucide-react'
import { useAuth } from '@/lib/auth-context'

const navItems = [
  { path: '/app', icon: LayoutDashboard, label: 'Dashboard' },
  { path: '/app/intake', icon: Inbox, label: 'Intake' },
  { path: '/app/bookings', icon: BookOpen, label: 'Bookings' },
  { path: '/app/schedule', icon: Calendar, label: 'Schedule' },
  { path: '/app/farmers', icon: Users, label: 'Farmers' },
  { path: '/app/fleet', icon: Truck, label: 'Fleet' },
  { path: '/app/jobs', icon: Zap, label: 'Jobs' },
  { path: '/app/maintenance', icon: Wrench, label: 'Maintenance' },
  { path: '/app/billing', icon: DollarSign, label: 'Billing' },
  { path: '/app/messages', icon: MessageSquare, label: 'Messages' },
  { path: '/app/settings', icon: Settings, label: 'Settings' },
]

export default function StaffNavigation({ mobile = false }: { mobile?: boolean }) {
  const location = useLocation()
  const { logout } = useAuth()

  if (mobile) {
    return (
      <div className="flex overflow-x-auto px-2 py-2">
        {navItems.map((item) => {
          const isActive = location.pathname === item.path
          const Icon = item.icon
          return (
            <Link
              key={item.path}
              to={item.path}
              className={`flex-shrink-0 flex flex-col items-center gap-1 px-3 py-2 rounded-lg transition-colors ${
                isActive
                  ? 'bg-primary text-primary-foreground'
                  : 'text-muted-foreground hover:bg-muted'
              }`}
              title={item.label}
            >
              <Icon size={20} />
              <span className="text-xs">{item.label}</span>
            </Link>
          )
        })}
        <button
          onClick={logout}
          className="flex-shrink-0 flex flex-col items-center gap-1 px-3 py-2 rounded-lg text-muted-foreground hover:bg-muted transition-colors ml-auto"
          title="Logout"
        >
          <LogOut size={20} />
          <span className="text-xs">Logout</span>
        </button>
      </div>
    )
  }

  // Desktop vertical navigation
  return (
    <nav className="flex flex-col items-center py-6 gap-4">
      {navItems.map((item) => {
        const isActive = location.pathname === item.path
        const Icon = item.icon
        return (
          <Link
            key={item.path}
            to={item.path}
            className={`w-12 h-12 rounded-lg flex items-center justify-center transition-colors ${
              isActive
                ? 'bg-primary-foreground text-primary'
                : 'text-primary-foreground hover:bg-primary/80'
            }`}
            title={item.label}
          >
            <Icon size={24} />
          </Link>
        )
      })}

      <div className="flex-1" />

      <button
        onClick={logout}
        className="w-12 h-12 rounded-lg flex items-center justify-center text-primary-foreground hover:bg-primary/80 transition-colors"
        title="Logout"
      >
        <LogOut size={24} />
      </button>
    </nav>
  )
}
