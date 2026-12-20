import { useState, useEffect } from 'react'
import { useNavigate, useSearchParams, Link } from 'react-router-dom'
import { useForm } from 'react-hook-form'
import { zodResolver } from '@hookform/resolvers/zod'
import { z } from 'zod'
import { useAuth } from '@/lib/auth-context'
import { getErrorMessage } from '@/lib/error-mapper'
import type { UserRole } from '@/lib/api-types'
import { toast } from 'sonner'

const loginSchema = z.object({
  phone: z
    .string()
    .trim()
    .regex(/^[6-9]\d{9}$/, 'Enter a valid 10-digit mobile number'),
  password: z.string().min(1, 'Password is required'),
})

type LoginFormData = z.infer<typeof loginSchema>

const DEMO_ACCOUNTS: Array<{ role: string; phone: string; note: string }> = [
  { role: 'Owner', phone: '9876500001', note: 'P&L, Payroll, Loans, Settings' },
  { role: 'Manager', phone: '9876500002', note: 'Ops, Queue, Tools, Dues' },
  { role: 'Mechanic', phone: '9876500003', note: 'Service, Parts, Fuel' },
  { role: 'Operator', phone: '9876500101', note: 'Hindi Field PWA' },
]

function roleHome(role: UserRole): string {
  if (role === 'OPERATOR') return '/op'
  if (role === 'MECHANIC') return '/app/maintenance'
  return '/app'
}

function isSafeNext(next: string | null, role: UserRole): string | null {
  if (
    !next ||
    !next.startsWith('/') ||
    next.startsWith('//') ||
    next.startsWith('/login')
  ) {
    return null
  }
  const isStaff = role === 'OWNER' || role === 'MANAGER' || role === 'MECHANIC'
  if (next.startsWith('/app') && !isStaff) return null
  if (next.startsWith('/op') && role !== 'OPERATOR') return null
  if (
    role === 'MECHANIC' &&
    next.startsWith('/app') &&
    !['/app/maintenance', '/app/fleet', '/app/fuel', '/app/tools'].some((p) =>
      next.startsWith(p)
    )
  ) {
    return null
  }
  if (role === 'MANAGER' && next.startsWith('/app/settings')) return null
  return next
}

export default function LoginPage() {
  const navigate = useNavigate()
  const [searchParams] = useSearchParams()
  const { login, isAuthenticated, user, sessionExpired, clearSessionExpired } =
    useAuth()
  const [isSubmitting, setIsSubmitting] = useState(false)

  const expiredParam =
    searchParams.get('reason') === 'expired' || sessionExpired
  const nextParam = searchParams.get('next')

  const {
    register,
    handleSubmit,
    setValue,
    formState: { errors },
    setError,
    clearErrors,
  } = useForm<LoginFormData>({
    resolver: zodResolver(loginSchema),
    defaultValues: { phone: '', password: '' },
  })

  useEffect(() => {
    if (isAuthenticated && user) {
      const target = isSafeNext(nextParam, user.role) || roleHome(user.role)
      navigate(target, { replace: true })
    }
  }, [isAuthenticated, user, navigate, nextParam])

  const onSubmit = async (data: LoginFormData) => {
    if (isSubmitting) return
    clearErrors('root')
    clearSessionExpired()
    try {
      setIsSubmitting(true)
      const loggedIn = await login(data)
      toast.success(`Welcome, ${loggedIn.name}`)
      const target =
        isSafeNext(nextParam, loggedIn.role) || roleHome(loggedIn.role)
      navigate(target, { replace: true })
    } catch (error) {
      const message = getErrorMessage(error)
      toast.error(message)
      setError('root', { type: 'manual', message })
    } finally {
      setIsSubmitting(false)
    }
  }

  const fillDemo = (phone: string) => {
    setValue('phone', phone, { shouldValidate: true })
    setValue('password', 'demo1234', { shouldValidate: true })
    clearErrors('root')
  }

  return (
    <div className="min-h-screen bg-gradient-to-br from-primary to-primary/90 flex items-center justify-center p-4">
      <div className="w-full max-w-md">
        <div className="bg-white rounded-2xl shadow-md p-6 sm:p-8">
          <div className="text-center mb-6">
            <h1 className="text-4xl font-display text-primary mb-1">Dharti</h1>
            <p className="text-sm text-muted-foreground">
              Agri Rentals · धरती कृषि किराया
            </p>
          </div>

          {expiredParam && (
            <div
              role="alert"
              className="mb-4 bg-warning/20 border border-warning text-foreground px-4 py-3 rounded-lg text-sm"
            >
              Your session expired. Please log in again to continue.
            </div>
          )}

          <form
            onSubmit={handleSubmit(onSubmit)}
            noValidate
            className="space-y-4"
          >
            <div>
              <label
                htmlFor="phone"
                className="block text-sm font-medium mb-1.5"
              >
                Phone Number
              </label>
              <input
                id="phone"
                type="tel"
                autoComplete="username"
                inputMode="numeric"
                maxLength={12}
                placeholder="Enter 10-digit mobile number"
                {...register('phone')}
                className={`w-full px-4 py-2.5 border rounded-lg focus:outline-none focus:ring-2 focus:ring-primary ${
                  errors.phone ? 'border-destructive' : 'border-border'
                }`}
              />
              {errors.phone && (
                <p role="alert" className="text-sm text-destructive mt-1">
                  {errors.phone.message}
                </p>
              )}
            </div>

            <div>
              <label
                htmlFor="password"
                className="block text-sm font-medium mb-1.5"
              >
                Password
              </label>
              <input
                id="password"
                type="password"
                autoComplete="current-password"
                placeholder="Enter password"
                {...register('password')}
                className={`w-full px-4 py-2.5 border rounded-lg focus:outline-none focus:ring-2 focus:ring-primary ${
                  errors.password ? 'border-destructive' : 'border-border'
                }`}
              />
              {errors.password && (
                <p role="alert" className="text-sm text-destructive mt-1">
                  {errors.password.message}
                </p>
              )}
            </div>

            {errors.root && (
              <div
                role="alert"
                data-testid="login-error"
                className="bg-destructive/10 border border-destructive text-destructive px-4 py-3 rounded-lg text-sm"
              >
                {errors.root.message}
              </div>
            )}

            <button
              type="submit"
              disabled={isSubmitting}
              className="w-full min-h-[44px] bg-primary text-primary-foreground py-2.5 rounded-lg hover:opacity-90 disabled:opacity-50 transition-opacity font-medium"
            >
              {isSubmitting ? 'Logging in...' : 'Login'}
            </button>
          </form>

          <div className="mt-4 text-center">
            <Link
              to="/queue"
              className="text-sm text-primary hover:underline font-medium"
            >
              View Public Fair Queue (निष्पक्ष कतार) →
            </Link>
          </div>

          <div className="mt-6 pt-5 border-t border-border">
            <h3 className="text-xs font-semibold text-muted-foreground mb-3">
              <span className="uppercase tracking-wide">Demo Credentials</span>{' '}
              <span className="font-normal">
                (click to fill · password:{' '}
                <code className="font-mono text-primary">demo1234</code>)
              </span>
            </h3>
            <div className="grid grid-cols-2 gap-2">
              {DEMO_ACCOUNTS.map((acc) => (
                <button
                  key={acc.phone}
                  type="button"
                  onClick={() => fillDemo(acc.phone)}
                  className="text-left border border-border rounded-lg p-2.5 hover:bg-secondary/60 transition-colors"
                >
                  <div className="text-xs font-semibold text-foreground">
                    {acc.role}
                  </div>
                  <div className="text-xs font-mono text-primary">
                    {acc.phone}
                  </div>
                  <div className="text-[11px] text-muted-foreground">
                    {acc.note}
                  </div>
                </button>
              ))}
            </div>
          </div>
        </div>
      </div>
    </div>
  )
}
