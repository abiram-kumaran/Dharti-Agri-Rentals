import { useEffect, useState, useCallback } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import {
  Wifi,
  WifiOff,
  RefreshCw,
  Play,
  Fuel,
  PauseCircle,
  CheckCircle2,
  AlertTriangle,
  Camera,
  CalendarOff,
} from 'lucide-react'
import { toast } from 'sonner'
import { useAuth } from '@/lib/auth-context'
import { apiJson } from '@/lib/api-client'
import { getErrorMessage } from '@/lib/error-mapper'
import { opDb, type QueuedAction } from '@/offline/db'
import { StatusChip, formatIstDateTime } from '@/components/ui/DataUI'

interface OpAssignment {
  id: number
  status: string
  work_start: string
  work_end: string
  booking?: {
    id: number
    token_no: number
    status: string
    service?: {
      code: string
      name: string
      name_hi?: string
      pricing_unit?: string
    }
  }
  farmer: { name: string; phone: string; village?: string }
  field?: {
    label: string
    area_acres: string
    entered_value?: string
    entered_unit?: string
  }
  service?: { code: string; name: string; name_hi?: string }
  machine?: { id?: number; asset_code: string; engine_hours?: string } | null
  implement?: { asset_code: string } | null
  job?: {
    id: number
    status: string
    start_hour_meter: string
    end_hour_meter: string | null
    final_area_acres: string | null
    recorded_area_acres: string | null
  } | null
}

function getServiceLabel(a: OpAssignment, lang: 'hi' | 'en'): string {
  const svc = a.booking?.service || a.service
  if (!svc) return 'Service'
  return lang === 'hi'
    ? svc.name_hi || svc.name || svc.code
    : svc.name || svc.code
}

export default function OperatorDashboardPage() {
  const { user, logout } = useAuth()
  const qc = useQueryClient()
  const [online, setOnline] = useState(navigator.onLine)
  const [lang, setLang] = useState<'hi' | 'en'>('hi')
  const [pendingCount, setPendingCount] = useState(0)
  const [syncing, setSyncing] = useState(false)
  const [selected, setSelected] = useState<OpAssignment | null>(null)
  const [startMeter, setStartMeter] = useState('1000')
  const [endMeter, setEndMeter] = useState('1003')
  const [area, setArea] = useState('3.00')
  const [finishPhoto, setFinishPhoto] = useState<File | null>(null)
  const [bdDesc, setBdDesc] = useState('')
  const [showLeave, setShowLeave] = useState(false)
  const [leaveStart, setLeaveStart] = useState('')
  const [leaveEnd, setLeaveEnd] = useState('')
  const [leaveReason, setLeaveReason] = useState('Own field work')
  const [idleMinutes, setIdleMinutes] = useState('30')
  const [idleReason, setIdleReason] = useState('STUCK_IN_SOIL')
  const [fuelLitres, setFuelLitres] = useState('10')
  const [fuelCost, setFuelCost] = useState('950')
  const [otp, setOtp] = useState('')
  const [disputeNote, setDisputeNote] = useState('')
  const [cachedRows, setCachedRows] = useState<OpAssignment[]>([])

  const refreshQueueCount = useCallback(async () => {
    const count = await opDb.actions
      .where('status')
      .anyOf('PENDING', 'FAILED')
      .count()
    setPendingCount(count)
  }, [])

  const syncQueue = useCallback(async () => {
    if (!navigator.onLine || syncing) return
    setSyncing(true)
    try {
      const items = await opDb.actions
        .where('status')
        .anyOf('PENDING', 'FAILED')
        .sortBy('client_recorded_at')
      let synced = 0
      for (const item of items) {
        await opDb.actions.update(item.client_uuid, { status: 'SYNCING' })
        try {
          await apiJson(item.url, {
            method: 'POST',
            body: JSON.stringify(item.payload),
          })
          await opDb.actions.update(item.client_uuid, {
            status: 'DONE',
            error: undefined,
          })
          synced += 1
        } catch (err) {
          const msg = getErrorMessage(err)
          await opDb.actions.update(item.client_uuid, {
            status: 'FAILED',
            attempts: item.attempts + 1,
            error: msg,
          })
        }
      }
      if (synced > 0) {
        toast.success(
          lang === 'hi'
            ? `${synced} कार्य सिंक हो गए`
            : `Synced ${synced} queued actions`
        )
        void qc.invalidateQueries({ queryKey: ['op-assignments'] })
      }
    } finally {
      setSyncing(false)
      await refreshQueueCount()
    }
  }, [lang, qc, refreshQueueCount, syncing])

  useEffect(() => {
    const onOnline = () => {
      setOnline(true)
      void syncQueue()
    }
    const onOffline = () => setOnline(false)
    window.addEventListener('online', onOnline)
    window.addEventListener('offline', onOffline)
    void refreshQueueCount()
    void opDb.assignments.toArray().then((rows) => {
      setCachedRows(rows.map((r) => r.payload as OpAssignment))
    })
    return () => {
      window.removeEventListener('online', onOnline)
      window.removeEventListener('offline', onOffline)
    }
  }, [refreshQueueCount, syncQueue])

  const { data, isLoading } = useQuery({
    queryKey: ['op-assignments'],
    queryFn: async () => {
      const res = await apiJson<{ count: number; results: OpAssignment[] }>(
        '/api/v1/operators/me/assignments'
      )
      await opDb.assignments.clear()
      await opDb.assignments.bulkPut(
        res.results.map((r) => ({
          id: r.id,
          payload: r,
          cached_at: new Date().toISOString(),
        }))
      )
      setCachedRows(res.results)
      return res
    },
    enabled: online,
    refetchInterval: 15000,
  })

  const assignments = data?.results || cachedRows

  const submitAction = async (
    type: QueuedAction['type'],
    url: string,
    payload: Record<string, unknown>,
    successMsg: string
  ) => {
    const client_uuid = (payload.client_uuid as string) || crypto.randomUUID()
    const body = {
      ...payload,
      client_uuid,
      client_recorded_at: new Date().toISOString(),
    }
    await opDb.actions.put({
      client_uuid,
      type,
      url,
      payload: body,
      client_recorded_at: new Date().toISOString(),
      status: 'PENDING',
      attempts: 0,
    })
    await refreshQueueCount()

    if (!navigator.onLine) {
      toast.info(
        lang === 'hi'
          ? 'ऑफ़लाइन सहेजा गया — नेटवर्क आते ही सिंक होगा'
          : 'Saved offline — will sync when online'
      )
      return
    }
    try {
      await apiJson(url, { method: 'POST', body: JSON.stringify(body) })
      await opDb.actions.update(client_uuid, { status: 'DONE' })
      toast.success(successMsg)
      await refreshQueueCount()
      const fresh = await qc.fetchQuery({
        queryKey: ['op-assignments'],
        queryFn: () =>
          apiJson<{ count: number; results: OpAssignment[] }>(
            '/api/v1/operators/me/assignments'
          ),
      })
      if (selected) {
        const updated = fresh.results.find((a) => a.id === selected.id) || null
        setSelected(updated)
      }
    } catch (err) {
      const msg = getErrorMessage(err)
      await opDb.actions.update(client_uuid, {
        status: 'FAILED',
        attempts: 1,
        error: msg,
      })
      await refreshQueueCount()
      toast.error(msg)
    }
  }

  return (
    <div className="max-w-lg mx-auto p-4 space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="inline-flex items-center gap-1.5 text-xs font-semibold px-3 py-1.5 rounded-full bg-white border border-border">
          {online ? (
            <Wifi size={14} className="text-success" />
          ) : (
            <WifiOff size={14} className="text-destructive" />
          )}
          {online
            ? lang === 'hi'
              ? 'ऑनलाइन'
              : 'Online'
            : lang === 'hi'
              ? 'ऑफ़लाइन'
              : 'Offline'}
        </div>
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => void syncQueue()}
            disabled={!online || syncing}
            className="inline-flex items-center gap-1 text-xs font-semibold px-3 py-1.5 rounded-full bg-secondary text-secondary-foreground disabled:opacity-50"
          >
            <RefreshCw size={13} className={syncing ? 'animate-spin' : ''} />
            {pendingCount > 0
              ? `${pendingCount} ${lang === 'hi' ? 'सिंक बाकी' : 'unsynced'}`
              : lang === 'hi'
                ? 'सिंक'
                : 'Sync'}
          </button>
          <button
            type="button"
            onClick={() => setLang((l) => (l === 'hi' ? 'en' : 'hi'))}
            className="text-xs font-semibold px-3 py-1.5 rounded-full bg-white border border-border"
          >
            {lang === 'hi' ? 'EN' : 'हिंदी'}
          </button>
          <button
            type="button"
            onClick={logout}
            className="text-xs font-semibold px-3 py-1.5 rounded-full bg-white border border-border text-destructive"
          >
            {lang === 'hi' ? 'लॉगआउट' : 'Logout'}
          </button>
        </div>
      </div>

      {!selected ? (
        <div className="space-y-3">
          <div className="flex items-center justify-between">
            <h2 className="text-2xl font-display text-primary">
              {lang === 'hi' ? 'आज के काम' : "Today's Assignments"}
            </h2>
            {user?.operator_id && (
              <button
                type="button"
                onClick={() => setShowLeave((v) => !v)}
                className="inline-flex items-center gap-1 text-xs font-semibold px-3 py-1.5 rounded-full bg-white border border-border"
              >
                <CalendarOff size={13} /> {lang === 'hi' ? 'छुट्टी' : 'Leave'}
              </button>
            )}
          </div>
          {showLeave && user?.operator_id && (
            <form
              onSubmit={(e) => {
                e.preventDefault()
                void apiJson(
                  `/api/v1/operators/${user.operator_id}/unavailability`,
                  {
                    method: 'POST',
                    body: JSON.stringify({
                      start: `${leaveStart}:00+05:30`,
                      end: `${leaveEnd}:00+05:30`,
                      reason: leaveReason.trim(),
                    }),
                  }
                )
                  .then(() => {
                    toast.success(
                      lang === 'hi'
                        ? 'छुट्टी दर्ज हो गई'
                        : 'Leave saved & schedule replanned'
                    )
                    setShowLeave(false)
                  })
                  .catch((err) => toast.error(getErrorMessage(err)))
              }}
              className="bg-white rounded-2xl border border-warning p-4 space-y-2 shadow-soft"
            >
              <div className="text-xs font-semibold text-foreground">
                {lang === 'hi' ? 'अपनी छुट्टी दर्ज करें' : 'Request Own Leave'}
              </div>
              <input
                type="datetime-local"
                required
                value={leaveStart}
                onChange={(e) => setLeaveStart(e.target.value)}
                className="w-full min-h-[42px] text-xs"
              />
              <input
                type="datetime-local"
                required
                value={leaveEnd}
                onChange={(e) => setLeaveEnd(e.target.value)}
                className="w-full min-h-[42px] text-xs"
              />
              <input
                type="text"
                required
                value={leaveReason}
                onChange={(e) => setLeaveReason(e.target.value)}
                placeholder="Reason"
                className="w-full min-h-[42px] text-xs"
              />
              <button
                type="submit"
                className="w-full min-h-[44px] bg-primary text-primary-foreground rounded-xl text-xs font-semibold"
              >
                {lang === 'hi' ? 'छुट्टी भेजें' : 'Submit Leave'}
              </button>
            </form>
          )}
          {isLoading && assignments.length === 0 && (
            <div className="bg-white rounded-2xl p-8 text-center text-sm text-muted-foreground">
              Loading...
            </div>
          )}
          {assignments.length === 0 && !isLoading && (
            <div className="bg-white rounded-2xl border border-border p-8 text-center text-sm text-muted-foreground">
              {lang === 'hi'
                ? 'आज कोई काम तय नहीं है।'
                : 'No assignments scheduled.'}
            </div>
          )}
          {assignments.map((a) => (
            <button
              key={a.id}
              type="button"
              onClick={() => {
                setSelected(a)
                setStartMeter(a.machine?.engine_hours || '1000')
                setArea(a.field?.area_acres || '3.00')
              }}
              className="w-full text-left bg-white rounded-2xl border border-border p-4 shadow-soft hover:border-primary transition-colors space-y-2 min-h-[64px]"
            >
              <div className="flex items-center justify-between gap-2">
                <span className="font-semibold text-base text-foreground">
                  {a.farmer?.name}
                </span>
                <StatusChip status={a.job?.status || a.status} />
              </div>
              <div className="text-sm text-muted-foreground">
                {getServiceLabel(a, lang)} · {a.machine?.asset_code || '—'}{' '}
                {a.implement ? `+ ${a.implement.asset_code}` : ''}
              </div>
              <div className="text-xs text-primary font-medium">
                {formatIstDateTime(a.work_start)} · {a.field?.area_acres || '—'}{' '}
                ac
              </div>
            </button>
          ))}
        </div>
      ) : (
        <div className="space-y-4">
          <button
            type="button"
            onClick={() => setSelected(null)}
            className="text-sm font-medium text-primary hover:underline"
          >
            ← {lang === 'hi' ? 'वापस' : 'Back to list'}
          </button>

          <div className="bg-white rounded-2xl border border-border p-5 space-y-2 shadow-soft">
            <div className="flex items-center justify-between">
              <h2 className="text-xl font-display text-primary">
                {selected.farmer?.name}
              </h2>
              <StatusChip status={selected.job?.status || selected.status} />
            </div>
            <p className="text-sm text-muted-foreground">
              {getServiceLabel(selected, lang)} · {selected.machine?.asset_code}{' '}
              {selected.implement ? `+ ${selected.implement.asset_code}` : ''}
            </p>
            <p className="text-xs text-foreground">
              {lang === 'hi' ? 'खेत क्षेत्रफल:' : 'Claimed area:'}{' '}
              <strong>{selected.field?.area_acres} ac</strong>
              {selected.field?.entered_unit === 'BIGHA'
                ? ` (${selected.field.entered_value} bigha)`
                : ''}
            </p>
          </div>

          {!selected.job && (
            <div className="bg-white rounded-2xl border border-border p-5 space-y-3 shadow-soft">
              <h3 className="font-semibold text-primary flex items-center gap-2">
                <Play size={16} />{' '}
                {lang === 'hi' ? '1. काम शुरू करें' : '1. Start Job'}
              </h3>
              <label className="block text-xs font-medium">
                {lang === 'hi' ? 'शुरुआती ऑवर मीटर' : 'Start Hour Meter'}
              </label>
              <input
                type="number"
                inputMode="decimal"
                value={startMeter}
                onChange={(e) => setStartMeter(e.target.value)}
                className="w-full min-h-[48px] text-lg"
              />
              <button
                type="button"
                onClick={() =>
                  void submitAction(
                    'START',
                    '/api/v1/jobs/start',
                    {
                      assignment_id: selected.id,
                      start_hour_meter: startMeter,
                    },
                    lang === 'hi' ? 'काम शुरू हो गया' : 'Job started'
                  )
                }
                className="w-full min-h-[52px] bg-primary text-primary-foreground rounded-xl font-semibold text-base"
              >
                {lang === 'hi' ? 'काम शुरू करें' : 'Start Job'}
              </button>
            </div>
          )}

          {selected.job?.status === 'STARTED' && (
            <>
              <div className="bg-white rounded-2xl border border-border p-5 space-y-3 shadow-soft">
                <h3 className="font-semibold text-primary flex items-center gap-2">
                  <PauseCircle size={16} />{' '}
                  {lang === 'hi' ? 'रुकावट दर्ज करें (Idle)' : 'Log Idle Time'}
                </h3>
                <div className="grid grid-cols-2 gap-2">
                  <select
                    value={idleReason}
                    onChange={(e) => setIdleReason(e.target.value)}
                    className="min-h-[48px]"
                  >
                    <option value="STUCK_IN_SOIL">
                      {lang === 'hi' ? 'मिट्टी में फँसा' : 'Stuck in soil'}
                    </option>
                    <option value="WEATHER">
                      {lang === 'hi' ? 'बारिश / मौसम' : 'Weather'}
                    </option>
                    <option value="FARMER_DELAY">
                      {lang === 'hi' ? 'किसान देरी' : 'Farmer delay'}
                    </option>
                    <option value="BREAKDOWN">
                      {lang === 'hi' ? 'खराबी' : 'Breakdown'}
                    </option>
                  </select>
                  <input
                    type="number"
                    inputMode="numeric"
                    value={idleMinutes}
                    onChange={(e) => setIdleMinutes(e.target.value)}
                    placeholder="min"
                    className="min-h-[48px]"
                  />
                </div>
                <button
                  type="button"
                  onClick={() =>
                    void submitAction(
                      'IDLE',
                      `/api/v1/jobs/${selected.job!.id}/idle`,
                      { reason: idleReason, minutes: Number(idleMinutes) },
                      lang === 'hi' ? 'रुकावट दर्ज हुई' : 'Idle logged'
                    )
                  }
                  className="w-full min-h-[48px] bg-secondary text-secondary-foreground rounded-xl font-semibold text-sm"
                >
                  {lang === 'hi' ? 'रुकावट जोड़ें' : 'Add Idle Event'}
                </button>
              </div>

              <div className="bg-white rounded-2xl border border-border p-5 space-y-3 shadow-soft">
                <h3 className="font-semibold text-primary flex items-center gap-2">
                  <Fuel size={16} />{' '}
                  {lang === 'hi' ? 'डीज़ल दर्ज करें' : 'Log Diesel'}
                </h3>
                <div className="grid grid-cols-2 gap-2">
                  <input
                    type="number"
                    inputMode="decimal"
                    value={fuelLitres}
                    onChange={(e) => setFuelLitres(e.target.value)}
                    placeholder="Litres"
                    className="min-h-[48px]"
                  />
                  <input
                    type="number"
                    inputMode="decimal"
                    value={fuelCost}
                    onChange={(e) => setFuelCost(e.target.value)}
                    placeholder="Cost ₹"
                    className="min-h-[48px]"
                  />
                </div>
                <button
                  type="button"
                  onClick={() =>
                    void submitAction(
                      'FUEL',
                      `/api/v1/jobs/${selected.job!.id}/fuel`,
                      {
                        litres: fuelLitres,
                        cost: fuelCost,
                        hour_meter_at_fill: startMeter,
                      },
                      lang === 'hi' ? 'डीज़ल दर्ज हुआ' : 'Fuel logged'
                    )
                  }
                  className="w-full min-h-[48px] bg-secondary text-secondary-foreground rounded-xl font-semibold text-sm"
                >
                  {lang === 'hi' ? 'डीज़ल जोड़ें' : 'Add Fuel Log'}
                </button>
              </div>

              <div className="bg-white rounded-2xl border border-border p-5 space-y-3 shadow-soft">
                <h3 className="font-semibold text-primary flex items-center gap-2">
                  <CheckCircle2 size={16} />{' '}
                  {lang === 'hi' ? 'काम पूरा करें' : 'Finish Job'}
                </h3>
                <input
                  type="number"
                  inputMode="decimal"
                  value={endMeter}
                  onChange={(e) => setEndMeter(e.target.value)}
                  placeholder="End Hour Meter"
                  className="w-full min-h-[48px]"
                />
                <input
                  type="number"
                  inputMode="decimal"
                  value={area}
                  onChange={(e) => setArea(e.target.value)}
                  placeholder="Recorded Area (acres)"
                  className="w-full min-h-[48px]"
                />
                <label className="flex items-center gap-2 border border-dashed border-primary/50 rounded-xl px-3 py-3 text-xs cursor-pointer bg-background">
                  <Camera size={16} className="text-primary flex-shrink-0" />
                  <span className="truncate">
                    {finishPhoto
                      ? finishPhoto.name
                      : lang === 'hi'
                        ? 'खेत की फोटो लें (वैकल्पिक)'
                        : 'Capture field photo (optional)'}
                  </span>
                  <input
                    type="file"
                    accept="image/jpeg,image/png"
                    capture="environment"
                    className="hidden"
                    onChange={(e) =>
                      setFinishPhoto(e.target.files?.[0] || null)
                    }
                  />
                </label>
                <button
                  type="button"
                  onClick={() => {
                    if (finishPhoto && navigator.onLine) {
                      const fd = new FormData()
                      fd.append('end_hour_meter', endMeter)
                      fd.append('recorded_area_acres', area)
                      fd.append('area_method', 'OPERATOR_ESTIMATE')
                      fd.append('ended_at', new Date().toISOString())
                      fd.append('finish_photo', finishPhoto)
                      void apiJson(`/api/v1/jobs/${selected.job!.id}/finish`, {
                        method: 'POST',
                        body: fd,
                      })
                        .then(async () => {
                          setFinishPhoto(null)
                          toast.success(
                            lang === 'hi'
                              ? 'फोटो सहित काम पूरा हुआ'
                              : 'Finished with photo'
                          )
                          const fresh = await qc.fetchQuery({
                            queryKey: ['op-assignments'],
                            queryFn: () =>
                              apiJson<{
                                count: number
                                results: OpAssignment[]
                              }>('/api/v1/operators/me/assignments'),
                          })
                          setSelected(
                            fresh.results.find((a) => a.id === selected.id) ||
                              null
                          )
                        })
                        .catch((err) => toast.error(getErrorMessage(err)))
                      return
                    }
                    void submitAction(
                      'FINISH',
                      `/api/v1/jobs/${selected.job!.id}/finish`,
                      {
                        end_hour_meter: endMeter,
                        recorded_area_acres: area,
                        area_method: 'OPERATOR_ESTIMATE',
                        ended_at: new Date().toISOString(),
                      },
                      lang === 'hi'
                        ? 'काम पूरा हुआ — पुष्टि बाकी'
                        : 'Job finished — awaiting confirm'
                    )
                  }}
                  className="w-full min-h-[52px] bg-primary text-primary-foreground rounded-xl font-semibold"
                >
                  {lang === 'hi' ? 'काम समाप्त करें' : 'Submit Finish'}
                </button>
              </div>

              {selected.machine?.id && (
                <div className="bg-white rounded-2xl border border-destructive/30 p-4 space-y-2 shadow-soft">
                  <div className="text-xs font-semibold text-destructive flex items-center gap-1.5">
                    <AlertTriangle size={14} />{' '}
                    {lang === 'hi'
                      ? 'मशीन खराब? तुरंत मैकेनिक को बताएं'
                      : 'Machine Breakdown? Alert Mechanic'}
                  </div>
                  <div className="flex gap-2">
                    <input
                      type="text"
                      value={bdDesc}
                      onChange={(e) => setBdDesc(e.target.value)}
                      placeholder={
                        lang === 'hi'
                          ? 'समस्या लिखें (जैसे बेल्ट टूट गई)'
                          : 'Issue description'
                      }
                      className="flex-1 min-h-[44px] text-xs"
                    />
                    <button
                      type="button"
                      onClick={() => {
                        if (!bdDesc.trim()) return
                        void apiJson('/api/v1/breakdowns', {
                          method: 'POST',
                          body: JSON.stringify({
                            machine_id: selected.machine!.id,
                            job_id: selected.job!.id,
                            description: bdDesc.trim(),
                          }),
                        })
                          .then(() => {
                            setBdDesc('')
                            toast.success(
                              lang === 'hi'
                                ? 'मैकेनिक को अलर्ट भेजा गया!'
                                : 'Mechanic alerted immediately!'
                            )
                            void qc.invalidateQueries({
                              queryKey: ['op-assignments'],
                            })
                          })
                          .catch((err) => toast.error(getErrorMessage(err)))
                      }}
                      className="px-3 bg-destructive text-white rounded-xl text-xs font-semibold"
                    >
                      {lang === 'hi' ? 'अलर्ट' : 'Alert'}
                    </button>
                  </div>
                </div>
              )}
            </>
          )}

          {selected.job?.status === 'AWAITING_CONFIRMATION' && (
            <div className="bg-white rounded-2xl border border-border p-5 space-y-3 shadow-soft">
              <h3 className="font-semibold text-primary">
                {lang === 'hi'
                  ? 'किसान पुष्टि (Confirm / Dispute)'
                  : 'Farmer Confirmation'}
              </h3>
              <p className="text-sm text-foreground">
                {lang === 'hi' ? 'दर्ज क्षेत्रफल:' : 'Recorded area:'}{' '}
                <strong>{selected.job.recorded_area_acres} ac</strong>
              </p>
              <div className="flex gap-2">
                <button
                  type="button"
                  onClick={() =>
                    void submitAction(
                      'CONFIRM',
                      `/api/v1/jobs/${selected.job!.id}/confirm`,
                      { method: 'ON_SCREEN' },
                      lang === 'hi'
                        ? 'बिल बन गया!'
                        : 'Confirmed & invoice generated!'
                    )
                  }
                  className="flex-1 min-h-[52px] bg-success text-white rounded-xl font-semibold"
                >
                  {lang === 'hi' ? 'पुष्टि करें' : 'Confirm'}
                </button>
                <button
                  type="button"
                  onClick={() =>
                    void apiJson(
                      `/api/v1/jobs/${selected.job!.id}/request-otp`,
                      { method: 'POST', body: JSON.stringify({}) }
                    )
                      .then(() =>
                        toast.success(
                          lang === 'hi'
                            ? 'OTP हिंदी संदेश में भेजा गया'
                            : 'OTP queued in Hindi outbox'
                        )
                      )
                      .catch((e) => toast.error(getErrorMessage(e)))
                  }
                  className="px-4 min-h-[52px] bg-secondary text-secondary-foreground rounded-xl font-semibold text-sm"
                >
                  OTP
                </button>
              </div>
              <div className="flex gap-2">
                <input
                  type="text"
                  value={otp}
                  onChange={(e) => setOtp(e.target.value)}
                  placeholder="OTP code"
                  className="flex-1 min-h-[44px]"
                />
                <button
                  type="button"
                  onClick={() =>
                    void submitAction(
                      'CONFIRM',
                      `/api/v1/jobs/${selected.job!.id}/confirm`,
                      { method: 'OTP', otp: otp.trim() },
                      lang === 'hi' ? 'OTP से पुष्टि हुई!' : 'Confirmed via OTP!'
                    )
                  }
                  className="px-4 bg-primary text-primary-foreground rounded-xl text-sm font-medium"
                >
                  Verify
                </button>
              </div>
              <div className="pt-2 border-t border-border space-y-2">
                <input
                  type="text"
                  value={disputeNote}
                  onChange={(e) => setDisputeNote(e.target.value)}
                  placeholder={
                    lang === 'hi'
                      ? 'आपत्ति कारण (कम से कम 10 अक्षर)'
                      : 'Dispute reason (min 10 chars)'
                  }
                  className="w-full min-h-[44px]"
                />
                <button
                  type="button"
                  onClick={() =>
                    void submitAction(
                      'DISPUTE',
                      `/api/v1/jobs/${selected.job!.id}/dispute`,
                      { reason: disputeNote.trim() },
                      lang === 'hi' ? 'आपत्ति दर्ज हुई' : 'Dispute flagged'
                    )
                  }
                  className="w-full min-h-[44px] border border-destructive text-destructive rounded-xl font-medium inline-flex items-center justify-center gap-1.5"
                >
                  <AlertTriangle size={15} />{' '}
                  {lang === 'hi' ? 'आपत्ति दर्ज करें' : 'Flag Dispute'}
                </button>
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  )
}
