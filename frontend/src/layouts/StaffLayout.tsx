import { Outlet, useNavigate } from 'react-router-dom'
import { useAuth } from '@/lib/auth-context'
import StaffNavigation from '@/components/navigation/StaffNavigation'

export default function StaffLayout() {
  const { user, logout } = useAuth()
  const navigate = useNavigate()

  const handleLogout = () => {
    logout()
    navigate('/login')
  }

  return (
    <div className="flex h-screen bg-background">
      {/* Left sidebar navigation - visible on lg+ */}
      <div className="hidden lg:flex lg:w-20 bg-primary flex-col border-r border-border">
        <StaffNavigation />
      </div>

      {/* Main content */}
      <div className="flex-1 flex flex-col overflow-hidden">
        {/* Top header */}
        <header className="bg-white border-b border-border px-4 md:px-6 py-4 flex justify-between items-center shadow-soft">
          <div>
            <h1 className="text-2xl font-display text-primary">
              धर्ती कृषि किराया
            </h1>
            <p className="text-xs md:text-sm text-muted-foreground">
              {user?.name} • {user?.role}
            </p>
          </div>
          <button
            onClick={handleLogout}
            className="px-4 py-2 rounded-lg bg-muted text-foreground hover:bg-muted/80 text-sm font-medium transition-colors"
          >
            Logout
          </button>
        </header>

        {/* Content area */}
        <main className="flex-1 overflow-auto p-4 md:p-6">
          <Outlet />
        </main>

        {/* Bottom navigation - visible on md and below */}
        <div className="lg:hidden fixed bottom-0 left-0 right-0 bg-white border-t border-border">
          <StaffNavigation mobile />
        </div>
      </div>
    </div>
  )
}
