import { useNavigate } from 'react-router-dom'
import { useAuth } from '@/lib/auth-context'

export default function ForbiddenPage() {
  const navigate = useNavigate()
  const { user } = useAuth()

  const homePath = user?.role === 'OPERATOR' ? '/op' : '/app'

  return (
    <div className="flex flex-col items-center justify-center min-h-screen bg-background p-6">
      <div className="bg-white rounded-2xl border border-border shadow-md p-8 max-w-md w-full text-center">
        <h1 className="text-6xl font-display font-bold text-destructive mb-3">403</h1>
        <h2 className="text-xl font-semibold text-foreground mb-2">Access Denied</h2>
        <p className="text-sm text-muted-foreground mb-6">
          Your role ({user?.role || 'UNKNOWN'}) does not have permission to view this page.
        </p>
        <div className="flex gap-3 justify-center">
          <button
            onClick={() => navigate(homePath, { replace: true })}
            className="bg-primary text-primary-foreground px-5 py-2.5 rounded-lg text-sm font-medium hover:opacity-90"
          >
            Go to my dashboard
          </button>
          <button
            onClick={() => navigate('/queue')}
            className="bg-muted text-foreground px-5 py-2.5 rounded-lg text-sm font-medium hover:opacity-80"
          >
            Public queue
          </button>
        </div>
      </div>
    </div>
  )
}

