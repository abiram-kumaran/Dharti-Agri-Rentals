import { useEffect, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { QueueItem } from '@/lib/api-types'
import { Toaster } from 'sonner'

export default function QueuePage() {
  const [lastUpdated, setLastUpdated] = useState<Date | null>(null)

  const { data: queueData, isLoading, error } = useQuery({
    queryKey: ['queue'],
    queryFn: async () => {
      const response = await fetch('/api/v1/queue')
      if (!response.ok) throw new Error('Failed to fetch queue')
      return response.json() as Promise<{ results: QueueItem[]; count: number }>
    },
    refetchInterval: 10000, // Poll every 10s
  })

  useEffect(() => {
    if (queueData) {
      setLastUpdated(new Date())
    }
  }, [queueData])

  const items = queueData?.results || []

  return (
    <div className="min-h-screen">
      <Toaster />
      <div className="max-w-4xl mx-auto">
        {/* Header */}
        <div className="mb-8">
          <h1 className="text-5xl font-display text-primary mb-2 italic">
            Fair Queue
          </h1>
          <p className="text-lg text-muted-foreground">
            निष्पक्ष कतार
          </p>
          {lastUpdated && (
            <p className="text-xs text-muted-foreground mt-4">
              Last updated: {lastUpdated.toLocaleTimeString('en-IN')}
            </p>
          )}
        </div>

        {/* Queue items */}
        <div className="space-y-3">
          {isLoading && (
            <div className="text-center py-12">
              <div className="animate-spin rounded-full h-12 w-12 border-b-2 border-primary mx-auto mb-4" />
              <p className="text-muted-foreground">Loading queue...</p>
            </div>
          )}

          {error && (
            <div className="bg-destructive/10 border border-destructive text-destructive px-6 py-4 rounded-lg">
              <p className="font-medium">Error loading queue</p>
              <p className="text-sm mt-1">Please try again later</p>
            </div>
          )}

          {!isLoading && !error && items.length === 0 && (
            <div className="bg-white rounded-lg p-8 text-center border border-border">
              <p className="text-muted-foreground text-lg">
                No bookings in queue
              </p>
            </div>
          )}

          {items.map((item) => (
            <div
              key={item.id}
              className="bg-white rounded-lg border border-border overflow-hidden hover:shadow-md transition-shadow"
            >
              <div className="flex items-center gap-4 p-4">
                {/* Position circle */}
                <div className="flex-shrink-0 w-12 h-12 rounded-full bg-primary text-primary-foreground flex items-center justify-center font-display text-lg font-bold">
                  {item.position}
                </div>

                {/* Token badge */}
                <div className="flex-shrink-0">
                  <div className="text-xs text-muted-foreground">Token</div>
                  <div className="text-2xl font-display font-bold text-primary">
                    {item.token}
                  </div>
                </div>

                {/* Info */}
                <div className="flex-1 min-w-0">
                  <div className="font-semibold text-foreground truncate">
                    {item.farmer_name}
                  </div>
                  <div className="text-sm text-muted-foreground">
                    {item.village} • {item.service}
                  </div>
                </div>

                {/* ETA */}
                <div className="flex-shrink-0 text-right">
                  <div className="text-xs text-muted-foreground">ETA</div>
                  <div className="text-lg font-semibold text-primary">
                    {item.eta || '—'}
                  </div>
                </div>

                {/* Status */}
                <div className="flex-shrink-0">
                  <span
                    className={`inline-block px-3 py-1 rounded-full text-xs font-medium ${
                      item.status === 'CONFIRMED'
                        ? 'bg-success/20 text-success'
                        : 'bg-warning/20 text-warning'
                    }`}
                  >
                    {item.status === 'CONFIRMED' ? 'Confirmed' : 'Waitlisted'}
                  </span>
                </div>
              </div>
            </div>
          ))}
        </div>

        {/* Footer */}
        <div className="mt-12 py-8 border-t border-border text-center text-sm text-muted-foreground">
          <p>Total bookings: {items.length}</p>
          <p className="text-xs mt-2">Page auto-refreshes every 10 seconds</p>
        </div>
      </div>
    </div>
  )
}
