import React from 'react'
import { AlertCircle, Inbox } from 'lucide-react'
import { getErrorMessage } from '@/lib/error-mapper'

export function formatINR(value: string | number | null | undefined): string {
  const num = Number(value ?? 0)
  if (Number.isNaN(num)) return '₹0.00'
  return new Intl.NumberFormat('en-IN', {
    style: 'currency',
    currency: 'INR',
    maximumFractionDigits: 2,
  }).format(num)
}

export function formatIstDateTime(iso: string | null | undefined): string {
  if (!iso) return '—'
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return '—'
  return d.toLocaleString('en-IN', {
    timeZone: 'Asia/Kolkata',
    day: '2-digit',
    month: 'short',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  })
}

export function formatIstDate(iso: string | null | undefined): string {
  if (!iso) return '—'
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return iso
  return d.toLocaleDateString('en-IN', {
    timeZone: 'Asia/Kolkata',
    day: '2-digit',
    month: 'short',
    year: 'numeric',
  })
}

export function StatusChip({
  status,
  label,
}: {
  status: string
  label?: string
}) {
  const s = (status || '').toUpperCase()
  let cls = 'bg-muted text-foreground'
  if (
    [
      'CONFIRMED',
      'PAID',
      'AVAILABLE',
      'IN_STORE',
      'COMPLETED',
      'BILLED',
      'DONE',
      'SENT',
      'OK',
      'RESOLVED',
      'CONVERTED',
    ].includes(s)
  ) {
    cls = 'bg-success/15 text-success'
  } else if (
    [
      'WAITLISTED',
      'PARTIAL',
      'REQUESTED',
      'PENDING',
      'DUE_SOON',
      'OPEN',
      'AWAITING_CONFIRMATION',
      'CHECKED_OUT',
      'STARTED',
      'SCHEDULED',
    ].includes(s)
  ) {
    cls = 'bg-warning/25 text-foreground'
  } else if (
    [
      'OVERDUE',
      'HARD_STOP',
      'CRITICAL',
      'HIGH',
      'DISPUTED',
      'OUT_OF_SERVICE',
      'PART_WAITING',
      'DEAD',
      'FAILED',
      'UNPAID',
      'RETIRED',
      'DAMAGED',
      'LOST',
      'UNDER_REPAIR',
    ].includes(s)
  ) {
    cls = 'bg-destructive/15 text-destructive'
  }
  return (
    <span
      className={`inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-semibold whitespace-nowrap ${cls}`}
    >
      {label || status}
    </span>
  )
}

export function PageHeader({
  title,
  subtitle,
  actions,
}: {
  title: string
  subtitle?: string
  actions?: React.ReactNode
}) {
  return (
    <div className="flex flex-wrap items-start justify-between gap-4 mb-6">
      <div className="min-w-0">
        <h2 className="text-3xl font-display text-primary leading-tight">
          {title}
        </h2>
        {subtitle && (
          <p className="text-sm text-muted-foreground mt-1">{subtitle}</p>
        )}
      </div>
      {actions && (
        <div className="flex flex-wrap items-center gap-2">{actions}</div>
      )}
    </div>
  )
}

export function LoadingCard({ label = 'Loading data...' }: { label?: string }) {
  return (
    <div className="bg-white rounded-2xl border border-border p-10 text-center">
      <div className="animate-spin rounded-full h-9 w-9 border-b-2 border-primary mx-auto mb-3" />
      <p className="text-sm text-muted-foreground">{label}</p>
    </div>
  )
}

export function ErrorBanner({
  error,
  onRetry,
}: {
  error: unknown
  onRetry?: () => void
}) {
  return (
    <div
      role="alert"
      className="bg-destructive/10 border border-destructive text-destructive rounded-xl p-4 flex flex-wrap items-center justify-between gap-3"
    >
      <div className="flex items-start gap-2.5">
        <AlertCircle size={18} className="mt-0.5 flex-shrink-0" />
        <div className="text-sm">{getErrorMessage(error)}</div>
      </div>
      {onRetry && (
        <button
          type="button"
          onClick={onRetry}
          className="px-3 py-1.5 rounded-lg bg-destructive text-white text-xs font-medium hover:opacity-90"
        >
          Retry
        </button>
      )}
    </div>
  )
}

export function EmptyState({
  title,
  subtitle,
}: {
  title: string
  subtitle?: string
}) {
  return (
    <div className="bg-white rounded-2xl border border-border p-10 text-center">
      <Inbox size={28} className="mx-auto text-muted-foreground mb-2" />
      <p className="font-medium text-foreground">{title}</p>
      {subtitle && (
        <p className="text-sm text-muted-foreground mt-1">{subtitle}</p>
      )}
    </div>
  )
}
