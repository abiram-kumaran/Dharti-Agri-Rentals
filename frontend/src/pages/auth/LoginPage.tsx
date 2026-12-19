import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useForm } from 'react-hook-form'
import { zodResolver } from '@hookform/resolvers/zod'
import { z } from 'zod'
import { useAuth } from '@/lib/auth-context'
import { getErrorMessage } from '@/lib/error-mapper'
import { Toaster, toast } from 'sonner'

const loginSchema = z.object({
  phone: z
    .string()
    .regex(/^[6-9]\d{9}$/, 'Enter a valid 10-digit mobile number'),
  password: z.string().min(1, 'Password is required'),
})

type LoginFormData = z.infer<typeof loginSchema>

export default function LoginPage() {
  const navigate = useNavigate()
  const { login } = useAuth()
  const [isLoading, setIsLoading] = useState(false)
  const {
    register,
    handleSubmit,
    formState: { errors },
    setError,
  } = useForm<LoginFormData>({
    resolver: zodResolver(loginSchema),
  })

  const onSubmit = async (data: LoginFormData) => {
    try {
      setIsLoading(true)
      console.log('[LoginPage] Logging in with:', data.phone)
      await login(data)
      console.log('[LoginPage] Login successful, navigating...')
      toast.success('Login successful')
      // Let auth context handle redirect based on role
      navigate('/')
    } catch (error) {
      console.error('[LoginPage] Login failed:', error)
      const message = getErrorMessage(error)
      toast.error(message)
      setError('root', { type: 'manual', message })
    } finally {
      setIsLoading(false)
    }
  }

  return (
    <div className="min-h-screen bg-gradient-to-br from-primary to-primary/90 flex items-center justify-center p-4">
      <Toaster />
      <div className="w-full max-w-md">
        <div className="bg-white rounded-2xl shadow-md p-8">
          {/* Header */}
          <div className="text-center mb-8">
            <h1 className="text-4xl font-display text-primary mb-2">
              Dharti
            </h1>
            <p className="text-muted-foreground">Agri Rentals</p>
          </div>

          {/* Form */}
          <form onSubmit={handleSubmit(onSubmit)} className="space-y-6">
            {/* Phone */}
            <div>
              <label htmlFor="phone" className="block text-sm font-medium mb-2">
                Phone Number
              </label>
              <input
                id="phone"
                type="tel"
                placeholder="Enter 10-digit mobile number"
                {...register('phone')}
                className={`w-full px-4 py-2 border rounded-lg focus:outline-none focus:ring-2 focus:ring-primary ${
                  errors.phone ? 'border-destructive' : 'border-border'
                }`}
              />
              {errors.phone && (
                <p className="text-sm text-destructive mt-1">{errors.phone.message}</p>
              )}
            </div>

            {/* Password */}
            <div>
              <label htmlFor="password" className="block text-sm font-medium mb-2">
                Password
              </label>
              <input
                id="password"
                type="password"
                placeholder="Enter password"
                {...register('password')}
                className={`w-full px-4 py-2 border rounded-lg focus:outline-none focus:ring-2 focus:ring-primary ${
                  errors.password ? 'border-destructive' : 'border-border'
                }`}
              />
              {errors.password && (
                <p className="text-sm text-destructive mt-1">{errors.password.message}</p>
              )}
            </div>

            {/* Root error */}
            {errors.root && (
              <div className="bg-destructive/10 border border-destructive text-destructive px-4 py-3 rounded-lg text-sm">
                {errors.root.message}
              </div>
            )}

            {/* Submit */}
            <button
              type="submit"
              disabled={isLoading}
              className="w-full bg-primary text-primary-foreground py-2 rounded-lg hover:opacity-90 disabled:opacity-50 transition-opacity font-medium"
            >
              {isLoading ? 'Logging in...' : 'Login'}
            </button>
          </form>

          {/* Demo credentials */}
          <div className="mt-8 pt-8 border-t border-border">
            <h3 className="text-sm font-semibold text-foreground mb-4">
              Demo Credentials
            </h3>
            <div className="space-y-3 text-sm">
              <div>
                <p className="text-xs text-muted-foreground mb-1">Owner</p>
                <code className="bg-muted px-2 py-1 rounded text-xs">
                  9876500001 / demo1234
                </code>
              </div>
              <div>
                <p className="text-xs text-muted-foreground mb-1">Manager</p>
                <code className="bg-muted px-2 py-1 rounded text-xs">
                  9876500002 / demo1234
                </code>
              </div>
              <div>
                <p className="text-xs text-muted-foreground mb-1">Mechanic</p>
                <code className="bg-muted px-2 py-1 rounded text-xs">
                  9876500003 / demo1234
                </code>
              </div>
              <div>
                <p className="text-xs text-muted-foreground mb-1">Operator</p>
                <code className="bg-muted px-2 py-1 rounded text-xs">
                  9876500004 / demo1234
                </code>
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>
  )
}
