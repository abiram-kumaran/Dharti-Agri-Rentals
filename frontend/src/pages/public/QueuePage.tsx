import { useEffect, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router-dom'

interface PublicQueueItem {
  token_no: number
  first_name: string
  village: string
  service: { code: string; name: string }
  position: number
  waitlist_position: number | null
  status: string
  estimated_start: string | null
  priority_tier: number
  window_start_local: string
  window_end_local: string
}

interface QueueOverrideLog {
  id: number
  booking_token_no: number
  from_tier: number
  to_tier: number
  reason: string
  actor_name: string
  at: string
}

const SERVICE_FILTERS = [
  { code: '', label: 'All Services' },
  { code: 'TRACTOR_ROTAVATOR', label: 'Rotavator' },
  { code: 'SEED_DRILL', label: 'Seed Drill' },
  { code: 'COMBINE', label: 'Combine' },
  { code: 'STRAW_REAPER', label: 'Straw Reaper' },
]

function formatIst(iso: string | null | undefined): string {
  if (!iso) return '—'
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return '—'
  return d.toLocaleString('en-IN', {
    timeZone: 'Asia/Kolkata',
    day: '2-digit',
    month: 'short',
    hour: '2-digit',
    minute: '2-digit',
  })
}

export default function QueuePage() {
  const [service, setService] = useState('')
  const [lastUpdated, setLastUpdated] = useState<Date | null>(null)

  const {
    data: queueData,
    isLoading,
    error,
    refetch,
  } = useQuery({
    queryKey: ['queue', service],
    queryFn: async () => {
      const qs = service ? `?service=${encodeURIComponent(service)}` : ''
      const response = await fetch(`/api/v1/queue${qs}`)
      if (!response.ok) throw new Error('Failed to fetch queue')
      return (await response.json()) as {
        results: PublicQueueItem[]
        count: number
      }
    },
    refetchInterval: 10000,
  })

  const { data: logData } = useQuery({
    queryKey: ['queue-log'],
    queryFn: async () => {
      const response = await fetch('/api/v1/queue/log')
      if (!response.ok) throw new Error('Failed to fetch queue log')
      return (await response.json()) as {
        results: QueueOverrideLog[]
        count: number
      }
    },
    refetchInterval: 30000,
  })

  useEffect(() => {
    if (queueData) setLastUpdated(new Date())
  }, [queueData])

  const items = queueData?.results || []
  const logs = logData?.results || []

  return (
    <div className="min-h-screen py-4">
      <div className="max-w-4xl mx-auto">
        <div className="flex flex-wrap items-start justify-between gap-4 mb-6">
          <div>
            <h1 className="text-4xl sm:text-5xl font-display text-primary mb-1 italic">
              Fair Queue
            </h1>
            <p className="text-base sm:text-lg text-foreground">
              निष्पक्ष कतार · Live booking order (phones &amp; full names hidden
              for privacy)
            </p>
            {lastUpdated && (
              <p className="text-xs text-foreground/80 mt-2">
                Last updated:{' '}
                {lastUpdated.toLocaleTimeString('en-IN', {
                  timeZone: 'Asia/Kolkata',
                })}{' '}
                IST
              </p>
            )}
          </div>
          <Link
            to="/login"
            className="px-4 py-2 rounded-full bg-primary text-primary-foreground text-sm font-medium hover:opacity-90"
          >
            Staff Login
          </Link>
        </div>

        <div
          className="flex flex-wrap gap-2 mb-6"
          role="tablist"
          aria-label="Filter by service"
        >
          {SERVICE_FILTERS.map((f) => (
            <button
              key={f.code || 'all'}
              type="button"
              role="tab"
              aria-selected={service === f.code}
              onClick={() => setService(f.code)}
              className={`px-4 py-2 rounded-full text-sm font-medium transition-colors ${
                service === f.code
                  ? 'bg-primary text-primary-foreground'
                  : 'bg-white text-foreground border border-border hover:bg-muted/40'
              }`}
            >
              {f.label}
            </button>
          ))}
        </div>

        <div className="space-y-3">
          {isLoading && (
            <div className="bg-white rounded-2xl border border-border p-10 text-center">
              <div className="animate-spin rounded-full h-10 w-10 border-b-2 border-primary mx-auto mb-3" />
              <p className="text-muted-foreground text-sm">Loading queue...</p>
            </div>
          )}

          {error && (
            <div className="bg-destructive/10 border border-destructive text-destructive px-6 py-4 rounded-xl flex items-center justify-between gap-4">
              <div>
                <p className="font-medium">Error loading queue</p>
                <p className="text-sm mt-0.5">
                  Please check your connection and try again.
                </p>
              </div>
              <button
                type="button"
                onClick={() => refetch()}
                className="px-3 py-1.5 rounded-lg bg-destructive text-white text-sm"
              >
                Retry
              </button>
            </div>
          )}

          {!isLoading && !error && items.length === 0 && (
            <div className="bg-white rounded-2xl p-8 text-center border border-border">
              <p className="text-muted-foreground text-base">
                No bookings in queue for this service.
              </p>
            </div>
          )}

          {items.map((item) => {
            const isConfirmed = item.status === 'CONFIRMED'
            return (
              <div
                key={item.token_no}
                className="bg-white rounded-2xl border border-border p-4 flex flex-wrap sm:flex-nowrap items-center gap-3 sm:gap-4 shadow-soft"
              >
                <div className="flex-shrink-0 w-11 h-11 rounded-full bg-primary text-primary-foreground flex items-center justify-center font-display text-lg font-bold">
                  {item.position}
                </div>

                <div className="flex-shrink-0 min-w-[64px]">
                  <div className="text-[11px] text-muted-foreground uppercase">
                    Token
                  </div>
                  <div className="text-xl font-display font-bold text-primary">
                    #{item.token_no}
                  </div>
                </div>

                <div className="flex-1 min-w-[140px]">
                  <div className="font-semibold text-foreground truncate">
                    {item.first_name}
                  </div>
                  <div className="text-sm text-muted-foreground truncate">
                    {item.village} · {item.service?.name || item.service?.code}
                  </div>
                </div>

                <div className="text-left sm:text-right min-w-[130px]">
                  <div className="text-[11px] text-muted-foreground uppercase">
                    Window / ETA
                  </div>
                  <div className="text-sm font-semibold text-primary">
                    {formatIst(item.estimated_start || item.window_start_local)}
                  </div>
                </div>

                <div className="flex-shrink-0">
                  <span
                    className={`inline-block px-3 py-1 rounded-full text-xs font-semibold ${
                      isConfirmed
                        ? 'bg-success/15 text-success'
                        : 'bg-warning/25 text-foreground'
                    }`}
                  >
                    {isConfirmed
                      ? 'Confirmed'
                      : item.waitlist_position
                        ? `Waitlist #${item.waitlist_position}`
                        : item.status}
                  </span>
                </div>
              </div>
            )
          })}
        </div>

        {logs.length > 0 && (
          <section className="mt-8 bg-white rounded-2xl border border-border p-5">
            <h2 className="text-lg font-display text-primary mb-3">
              Priority Override Log (पारदर्शिता लॉग)
            </h2>
            <div className="space-y-2 text-sm">
              {logs.map((entry) => (
                <div
                  key={entry.id}
                  className="flex flex-wrap justify-between gap-2 border-b border-border/60 pb-2 last:border-0"
                >
                  <div>
                    <span className="font-semibold">
                      Token #{entry.booking_token_no}
                    </span>{' '}
                    <span className="text-muted-foreground">
                      Tier {entry.from_tier} → {entry.to_tier} · {entry.reason}
                    </span>
                  </div>
                  <div className="text-xs text-muted-foreground">
                    {entry.actor_name} · {formatIst(entry.at)}
                  </div>
                </div>
              ))}
            </div>
          </section>
        )}

        <div className="mt-10 py-6 border-t border-primary/20 text-center text-xs text-foreground/80">
          <p>
            Total active in queue: {items.length} · Auto-refreshes every 10
            seconds
          </p>
        </div>
      </div>
    </div>
  )
}
