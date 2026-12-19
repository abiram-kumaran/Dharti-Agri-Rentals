import { useAuth } from '@/lib/auth-context'

export default function DashboardPage() {
  const { user } = useAuth()

  return (
    <div>
      <div className="mb-8">
        <h1 className="text-4xl font-display font-bold text-primary mb-2">
          नमस्ते, {user?.name}
        </h1>
        <p className="text-lg text-muted-foreground">
          Welcome to your dashboard
        </p>
      </div>

      {/* KPI Cards Grid */}
      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-6 mb-8">
        {/* Income Card */}
        <div className="card">
          <p className="text-sm text-muted-foreground mb-1">Total Income</p>
          <p className="text-3xl font-display font-bold text-primary mb-2">
            ₹2,45,000
          </p>
          <p className="text-xs text-success">↑ 12% from last week</p>
        </div>

        {/* Cost Card */}
        <div className="card">
          <p className="text-sm text-muted-foreground mb-1">Running Cost</p>
          <p className="text-3xl font-display font-bold text-destructive mb-2">
            ₹85,000
          </p>
          <p className="text-xs text-muted-foreground">Fuel, maintenance, etc.</p>
        </div>

        {/* Profit Card */}
        <div className="card">
          <p className="text-sm text-muted-foreground mb-1">Net Profit</p>
          <p className="text-3xl font-display font-bold text-primary mb-2">
            ₹1,60,000
          </p>
          <p className="text-xs text-success">↑ 8% margin</p>
        </div>

        {/* Utilisation Card */}
        <div className="card">
          <p className="text-sm text-muted-foreground mb-1">Machine Utilisation</p>
          <p className="text-3xl font-display font-bold text-primary mb-2">
            82%
          </p>
          <p className="text-xs text-muted-foreground">Average across fleet</p>
        </div>
      </div>

      {/* Quick Actions */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
        {/* Info Card */}
        <div className="card">
          <h2 className="text-lg font-semibold text-foreground mb-4">
            Account Info
          </h2>
          <div className="space-y-3">
            <div>
              <p className="text-xs text-muted-foreground">Name</p>
              <p className="text-sm font-medium">{user?.name}</p>
            </div>
            <div>
              <p className="text-xs text-muted-foreground">Phone</p>
              <p className="text-sm font-medium">{user?.phone}</p>
            </div>
            <div>
              <p className="text-xs text-muted-foreground">Role</p>
              <p className="text-sm font-medium">{user?.role}</p>
            </div>
          </div>
        </div>

        {/* Features Card */}
        <div className="card">
          <h2 className="text-lg font-semibold text-foreground mb-4">
            Available Features
          </h2>
          <ul className="space-y-2 text-sm">
            <li className="flex items-start gap-2">
              <span className="text-primary">✓</span>
              <span>View fair queue and bookings</span>
            </li>
            <li className="flex items-start gap-2">
              <span className="text-primary">✓</span>
              <span>Schedule machine operators</span>
            </li>
            <li className="flex items-start gap-2">
              <span className="text-primary">✓</span>
              <span>Track jobs and billing</span>
            </li>
            <li className="flex items-start gap-2">
              <span className="text-primary">✓</span>
              <span>View reports and analytics</span>
            </li>
          </ul>
        </div>
      </div>
    </div>
  )
}
