import { Link, useLocation } from 'react-router-dom'
import {
  LayoutDashboard,
  Inbox,
  BookOpen,
  Calendar,
  Users,
  Truck,
  Fuel,
  Zap,
  SprayCan,
  Wrench,
  DollarSign,
  MessageSquare,
  Settings,
  LogOut,
  CalendarRange,
  Scale,
  CloudRain,
  Ruler,
  Download,
} from 'lucide-react'
import { useAuth } from '@/lib/auth-context'
import { useFeatureFlags, type FeatureFlagName } from '@/lib/flags'
import type { UserRole } from '@/lib/api-types'

interface NavItem {
  path: string
  icon: typeof LayoutDashboard
  label: string
  exact?: boolean
  roles: UserRole[]
  flag?: FeatureFlagName
}

const navItems: NavItem[] = [
  { path: '/app', icon: LayoutDashboard, label: 'Dashboard', exact: true, roles: ['OWNER', 'MANAGER'] },
  { path: '/app/intake', icon: Inbox, label: 'Intake', roles: ['OWNER', 'MANAGER'] },
  { path: '/app/bookings', icon: BookOpen, label: 'Bookings', roles: ['OWNER', 'MANAGER'] },
  { path: '/app/schedule', icon: Calendar, label: 'Schedule', roles: ['OWNER', 'MANAGER'] },
  { path: '/app/farmers', icon: Users, label: 'Farmers', roles: ['OWNER', 'MANAGER'] },
  { path: '/app/fleet', icon: Truck, label: 'Fleet', roles: ['OWNER', 'MANAGER', 'MECHANIC'] },
  { path: '/app/fuel', icon: Fuel, label: 'Fuel', roles: ['OWNER', 'MANAGER', 'MECHANIC'] },
  { path: '/app/jobs', icon: Zap, label: 'Jobs', roles: ['OWNER', 'MANAGER'] },
  { path: '/app/tools', icon: SprayCan, label: 'Tools', roles: ['OWNER', 'MANAGER', 'MECHANIC'] },
  { path: '/app/maintenance', icon: Wrench, label: 'Maintenance', roles: ['OWNER', 'MANAGER', 'MECHANIC'] },
  { path: '/app/billing', icon: DollarSign, label: 'Billing', roles: ['OWNER', 'MANAGER'] },
  { path: '/app/messages', icon: MessageSquare, label: 'Messages', roles: ['OWNER', 'MANAGER'] },
  { path: '/app/planner', icon: CalendarRange, label: 'Planner', roles: ['OWNER', 'MANAGER'], flag: 'FEATURE_CAPACITY_PLANNER' },
  { path: '/app/fairness', icon: Scale, label: 'Fairness', roles: ['OWNER', 'MANAGER'], flag: 'FEATURE_FAIRNESS_LEDGER' },
  { path: '/app/replan', icon: CloudRain, label: 'Re-plan', roles: ['OWNER', 'MANAGER'], flag: 'FEATURE_REPLAN' },
  { path: '/app/area-ledger', icon: Ruler, label: 'Area Ledger', roles: ['OWNER', 'MANAGER'], flag: 'FEATURE_AREA_LEDGER' },
  { path: '/app/odoo-export', icon: Download, label: 'Odoo Export', roles: ['OWNER', 'MANAGER'], flag: 'FEATURE_ODOO_EXPORT' },
  { path: '/app/settings', icon: Settings, label: 'Settings', roles: ['OWNER'] },
]

export default function StaffNavigation({ mobile = false }: { mobile?: boolean }) {
  const location = useLocation()
  const { logout, user } = useAuth()
  const { flags } = useFeatureFlags()

  const visibleItems = navItems.filter(
    (item) => user && item.roles.includes(user.role) && (!item.flag || flags[item.flag]),
  )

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
    <nav aria-label="Primary sidebar navigation" className="flex flex-col items-center py-4 gap-1 h-full overflow-y-auto">
      {visibleItems.map((item) => {
        const isActive = isItemActive(item.path, item.exact)
        const Icon = item.icon
        return (
          <Link
            key={item.path}
            to={item.path}
            className={`w-12 h-10 rounded-xl flex items-center justify-center transition-colors flex-shrink-0 ${
              isActive
                ? 'bg-primary-foreground text-primary shadow-sm'
                : 'text-primary-foreground/85 hover:bg-white/10'
            }`}
            title={item.label}
            aria-label={item.label}
          >
            <Icon size={19} />
          </Link>
        )
      })}

      <div className="flex-1 min-h-[12px]" />

      <button
        type="button"
        onClick={logout}
        className="w-12 h-10 rounded-xl flex items-center justify-center text-primary-foreground/85 hover:bg-white/10 transition-colors flex-shrink-0"
        title="Logout"
        aria-label="Logout"
      >
        <LogOut size={19} />
      </button>
    </nav>
  )
}
