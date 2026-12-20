import { useState } from 'react'
import { Link } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  Bell,
  CalendarOff,
  CheckCircle2,
  MapPin,
  Ruler,
  ShieldAlert,
  Wrench,
} from 'lucide-react'
import { toast } from 'sonner'
import { useAuth } from '@/lib/auth-context'
import { apiJson } from '@/lib/api-client'
import { getErrorMessage } from '@/lib/error-mapper'
import {
  ErrorBanner,
  LoadingCard,
  PageHeader,
  formatIstDateTime,
} from '@/components/ui/DataUI'

interface NotificationRow {
  message_id: number
  template_code: string
  payload: {
    machine?: string
    description?: string
    village?: string
    status_label?: string
    actor_name?: string
    message?: string
    start_text?: string
    end_text?: string
    reason?: string
    token_no?: number | string
    claimed_acres?: string
    measured_acres?: string
    tolerance_pct?: number | string
  }
  rendered_text: string
  status: 'PENDING' | 'SENT' | 'FAILED' | 'DEAD'
  created_at: string | null
  sent_at: string | null
}

interface NotificationsResponse {
  count: number
  unread_count: number
  results: NotificationRow[]
}

const ROLE_SUBTITLE: Record<string, string> = {
  OWNER:
    'Operational alerts, mechanic escalations, area disputes, and notices sent directly to your account.',
  MANAGER:
    'Breakdown alerts, area disputes, and notices sent directly to your account.',
  MECHANIC:
    'Only breakdown/service alerts and account notices assigned to your mechanic login.',
  OPERATOR:
    'Only account and job notices sent directly to your operator login.',
}

export default function MechanicNotificationsPage() {
  const { user } = useAuth()
  const qc = useQueryClient()
  const [filter, setFilter] = useState<'ALL' | 'PENDING'>('ALL')
  const isRestricted =
    user?.employment_status === 'SUSPENDED' ||
    user?.employment_status === 'TERMINATED'
  const canOpenMaintenance =
    !isRestricted &&
    (user?.role === 'OWNER' ||
      user?.role === 'MANAGER' ||
      user?.role === 'MECHANIC')

  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ['role-notifications', user?.id, filter],
    queryFn: () =>
      apiJson<NotificationsResponse>(
        `/api/v1/notifications/me${filter === 'PENDING' ? '?status=PENDING' : ''}`
      ),
    refetchInterval: 15_000,
  })

  const ackMutation = useMutation({
    mutationFn: (id: number) =>
      apiJson(`/api/v1/notifications/me/${id}/ack`, { method: 'POST' }),
    onSuccess: () => {
      toast.success('Notification acknowledged')
      void qc.invalidateQueries({ queryKey: ['role-notifications'] })
      void qc.invalidateQueries({ queryKey: ['notifications-badge'] })
    },
    onError: (err) => toast.error(getErrorMessage(err)),
  })

  const alerts = data?.results || []
  const unread = data?.unread_count ?? 0

  return (
    <div className="space-y-5">
      <PageHeader
        title="Notifications"
        subtitle={
          isRestricted
            ? `Your account is ${user?.employment_status?.toLowerCase()}. Only your Notifications tab is accessible until you are reinstated.`
            : (user?.role && ROLE_SUBTITLE[user.role]) ||
              'Notifications scoped strictly to your role.'
        }
        actions={
          <div className="inline-flex rounded-full bg-white border border-border p-1 shadow-sm">
            {(
              [
                ['ALL', 'All'],
                ['PENDING', `New (${unread})`],
              ] as const
            ).map(([key, label]) => (
              <button
                key={key}
                type="button"
                onClick={() => setFilter(key)}
                className={`px-4 py-1.5 rounded-full text-xs font-semibold transition-colors ${
                  filter === key
                    ? 'bg-primary text-primary-foreground shadow-sm'
                    : 'text-foreground hover:bg-muted/60'
                }`}
              >
                {label}
              </button>
            ))}
          </div>
        }
      />

      {isLoading && <LoadingCard label="Loading your notifications..." />}
      {error && <ErrorBanner error={error} onRetry={() => void refetch()} />}

      <div className="space-y-3">
        {alerts.map((alert) => {
          const isPending = alert.status === 'PENDING'
          const isStatus = alert.template_code === 'EMPLOYEE_STATUS'
          const isLeave = alert.template_code === 'EMPLOYEE_LEAVE'
          const isDispute = alert.template_code === 'AREA_DISPUTE'
          const isMechanicAlert = alert.template_code === 'MECHANIC_ALERT'

          const statusLabel = alert.payload?.status_label || ''
          const headline = isStatus
            ? `Account Update: ${statusLabel} — ${alert.payload?.message || ''}`
            : isLeave
              ? `Leave Recorded: ${alert.payload?.start_text || ''} → ${alert.payload?.end_text || ''} (${alert.payload?.reason || ''})`
              : isDispute
                ? `Area Dispute on Token #${alert.payload?.token_no ?? '—'} (Claimed ${alert.payload?.claimed_acres} ac vs Measured ${alert.payload?.measured_acres} ac)`
                : alert.payload?.description || alert.rendered_text

          return (
            <div
              key={alert.message_id}
              className={`rounded-2xl border p-4 shadow-soft transition-colors ${
                isStatus && statusLabel === 'TERMINATED'
                  ? 'bg-red-50 border-red-200'
                  : isStatus && statusLabel === 'SUSPENDED'
                    ? 'bg-amber-50 border-amber-300'
                    : isPending
                      ? 'bg-secondary/45 border-primary/40'
                      : 'bg-white border-border'
              }`}
            >
              <div className="flex flex-col sm:flex-row sm:items-start justify-between gap-3">
                <div className="space-y-1.5 min-w-0">
                  <div className="flex flex-wrap items-center gap-2">
                    {isMechanicAlert && (
                      <>
                        <span className="inline-flex items-center gap-1 rounded-full bg-primary px-2.5 py-0.5 text-xs font-semibold text-primary-foreground">
                          <Wrench size={12} />{' '}
                          {alert.payload?.machine || 'Machine'}
                        </span>
                        <span className="inline-flex items-center gap-1 rounded-full bg-white border border-border px-2.5 py-0.5 text-xs text-muted-foreground">
                          <MapPin size={12} />{' '}
                          {alert.payload?.village || 'Indore'}
                        </span>
                      </>
                    )}
                    {isStatus && (
                      <span className="inline-flex items-center gap-1 rounded-full bg-primary px-2.5 py-0.5 text-xs font-semibold text-primary-foreground">
                        <ShieldAlert size={12} />{' '}
                        {statusLabel || 'STATUS UPDATE'}
                      </span>
                    )}
                    {isLeave && (
                      <span className="inline-flex items-center gap-1 rounded-full bg-secondary px-2.5 py-0.5 text-xs font-semibold text-primary border border-primary/25">
                        <CalendarOff size={12} /> Leave
                      </span>
                    )}
                    {isDispute && (
                      <span className="inline-flex items-center gap-1 rounded-full bg-primary px-2.5 py-0.5 text-xs font-semibold text-primary-foreground">
                        <Ruler size={12} /> Area Dispute
                      </span>
                    )}
                    {isPending ? (
                      <span className="rounded-full bg-red-100 border border-red-200 px-2.5 py-0.5 text-[11px] font-semibold text-red-700">
                        New
                      </span>
                    ) : (
                      <span className="rounded-full bg-emerald-50 border border-emerald-200 px-2.5 py-0.5 text-[11px] font-medium text-emerald-700">
                        Acknowledged
                      </span>
                    )}
                    {alert.created_at && (
                      <span className="text-xs text-muted-foreground">
                        {formatIstDateTime(alert.created_at)}
                      </span>
                    )}
                  </div>
                  <p className="text-sm font-semibold text-foreground">
                    {headline}
                  </p>
                  {(isStatus || isLeave) && alert.payload?.actor_name && (
                    <p className="text-xs text-muted-foreground">
                      From:{' '}
                      <span className="font-medium text-foreground">
                        {alert.payload.actor_name}
                      </span>
                    </p>
                  )}
                  <p
                    className="text-xs text-muted-foreground leading-relaxed"
                    lang="hi"
                  >
                    {alert.rendered_text}
                  </p>
                </div>

                <div className="flex flex-wrap items-center gap-2 flex-shrink-0">
                  {isMechanicAlert && canOpenMaintenance && (
                    <Link
                      to="/app/maintenance"
                      className="inline-flex items-center gap-1.5 rounded-lg border border-border bg-white px-3 py-1.5 text-xs font-medium text-foreground hover:bg-muted/60"
                    >
                      Open Maintenance
                    </Link>
                  )}
                  {isPending && (
                    <button
                      type="button"
                      disabled={ackMutation.isPending}
                      onClick={() => ackMutation.mutate(alert.message_id)}
                      className="inline-flex items-center gap-1.5 rounded-lg bg-primary px-3 py-1.5 text-xs font-semibold text-primary-foreground hover:opacity-90 disabled:opacity-50"
                    >
                      <CheckCircle2 size={14} /> Acknowledge
                    </button>
                  )}
                </div>
              </div>
            </div>
          )
        })}

        {!isLoading && !error && alerts.length === 0 && (
          <div className="bg-white rounded-2xl border border-border p-10 text-center space-y-2 shadow-soft">
            <div className="w-11 h-11 rounded-2xl bg-secondary text-primary flex items-center justify-center mx-auto">
              <Bell size={20} />
            </div>
            <p className="text-sm font-medium text-foreground">
              {filter === 'PENDING'
                ? 'No new notifications right now.'
                : 'No notifications yet.'}
            </p>
            <p className="text-xs text-muted-foreground">
              Messages and alerts for your role will appear here automatically.
            </p>
          </div>
        )}
      </div>
    </div>
  )
}
