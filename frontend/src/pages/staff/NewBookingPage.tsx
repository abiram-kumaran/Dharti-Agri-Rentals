import { useEffect, useState } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { toast } from 'sonner'
import { apiJson } from '@/lib/api-client'
import { getErrorMessage } from '@/lib/error-mapper'
import { PageHeader, StatusChip } from '@/components/ui/DataUI'

interface Village {
  id: number
  name: string
  district: string
  bigha_acres: string | null
}
interface ServiceType {
  code: string
  name: string
  pricing_unit: string
  base_rate: string
}
interface FarmerMatch {
  id: number
  name: string
  phone: string
  village: { id: number; name: string }
  fields?: Array<{
    id: number
    label: string
    area_acres: string
    entered_unit: string
    entered_value: string
  }>
}

function defaultTomorrow(hour: number): string {
  const d = new Date()
  d.setDate(d.getDate() + 1)
  d.setHours(hour, 0, 0, 0)
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:00`
}

export default function NewBookingPage() {
  const navigate = useNavigate()
  const qc = useQueryClient()
  const [params] = useSearchParams()

  const [mode, setMode] = useState<'single' | 'group'>('single')
  const [groupId, setGroupId] = useState('')
  const [phone, setPhone] = useState(params.get('phone') || '')
  const [farmerName, setFarmerName] = useState('')
  const [villageId, setVillageId] = useState<string>('')
  const [lookedUpFarmer, setLookedUpFarmer] = useState<FarmerMatch | null>(null)
  const [fieldId, setFieldId] = useState<string>('')
  const [newFieldLabel, setNewFieldLabel] = useState('Main Field')
  const [fieldValue, setFieldValue] = useState('12')
  const [fieldUnit, setFieldUnit] = useState<'BIGHA' | 'ACRE' | 'HECTARE'>(
    'BIGHA'
  )
  const [convertedAcres, setConvertedAcres] = useState<string | null>(null)
  const [serviceCode, setServiceCode] = useState('TRACTOR_ROTAVATOR')
  const [crop, setCrop] = useState('SOYBEAN')
  const [windowStart, setWindowStart] = useState(defaultTomorrow(6))
  const [windowEnd, setWindowEnd] = useState(defaultTomorrow(9))
  const [source, setSource] = useState('CALL')
  const [notes, setNotes] = useState('')
  const [result, setResult] = useState<{
    status: string
    token_no?: number
    message_preview?: string
    queue_position?: number | null
  } | null>(null)
  const [formError, setFormError] = useState<string | null>(null)

  const { data: villages = [] } = useQuery({
    queryKey: ['villages'],
    queryFn: () => apiJson<Village[]>('/api/v1/villages'),
  })
  const { data: services = [] } = useQuery({
    queryKey: ['service-types'],
    queryFn: () => apiJson<ServiceType[]>('/api/v1/service-types'),
  })
  const { data: groups = [] } = useQuery({
    queryKey: ['groups'],
    queryFn: () =>
      apiJson<
        Array<{
          id: number
          name: string
          member_count?: number
          village?: { name: string } | string
        }>
      >('/api/v1/groups'),
    enabled: mode === 'group',
  })

  const groupSubmitMutation = useMutation({
    mutationFn: () => {
      const payload: Record<string, unknown> = {
        group_id: Number(groupId || groups[0]?.id),
        service_type: serviceCode,
        window_start: `${windowStart}:00+05:30`,
        window_end: `${windowEnd}:00+05:30`,
        source,
        notes: notes.trim() || 'Group booking created by staff',
      }
      if (serviceCode === 'SEED_DRILL') payload.crop = crop
      return apiJson<{
        parent: { token_no: number }
        confirmed: number
        waitlisted: number
      }>('/api/v1/bookings/group', {
        method: 'POST',
        body: JSON.stringify(payload),
      })
    },
    onSuccess: (res) => {
      setFormError(null)
      toast.success(
        `Group booking #${res.parent.token_no}: ${res.confirmed} confirmed, ${res.waitlisted} waitlisted`
      )
      void qc.invalidateQueries({ queryKey: ['bookings'] })
      void qc.invalidateQueries({ queryKey: ['queue'] })
      navigate('/app/bookings')
    },
    onError: (err) => {
      const msg = getErrorMessage(err)
      setFormError(msg)
      toast.error(msg)
    },
  })

  useEffect(() => {
    if (villages.length > 0 && !villageId) {
      setVillageId(String(villages[0].id))
    }
  }, [villages, villageId])

  // Live bigha -> acres preview
  useEffect(() => {
    const val = Number(fieldValue)
    if (!val || val <= 0 || !villageId) {
      setConvertedAcres(null)
      return
    }
    const vObj = villages.find((v) => String(v.id) === villageId)
    const qs = new URLSearchParams({
      district: vObj?.district || 'Indore',
      village: villageId,
      value: String(val),
      unit: fieldUnit,
    })
    let cancelled = false
    apiJson<{ area_acres?: string; acres?: string }>(
      `/api/v1/units/convert?${qs}`
    )
      .then((res) => {
        if (!cancelled) setConvertedAcres(res.area_acres || res.acres || null)
      })
      .catch(() => {
        if (!cancelled) setConvertedAcres(null)
      })
    return () => {
      cancelled = true
    }
  }, [fieldValue, fieldUnit, villageId, villages])

  const handleLookup = async () => {
    const p = phone.trim()
    if (!/^[6-9]\d{9}$/.test(p)) {
      toast.error('Enter a valid 10-digit mobile number first')
      return
    }
    try {
      const res = await apiJson<FarmerMatch>(
        `/api/v1/farmers/lookup?phone=${p}`
      )
      setLookedUpFarmer(res)
      setFarmerName(res.name)
      if (res.village?.id) setVillageId(String(res.village.id))
      if (res.fields && res.fields.length > 0)
        setFieldId(String(res.fields[0].id))
      toast.success(`Found farmer: ${res.name}`)
    } catch {
      setLookedUpFarmer(null)
      setFieldId('')
      toast.info('New phone number — fill name & village to create farmer.')
    }
  }

  const submitMutation = useMutation({
    mutationFn: () => {
      const payload: Record<string, unknown> = {
        service_type: serviceCode,
        window_start: `${windowStart}:00+05:30`,
        window_end: `${windowEnd}:00+05:30`,
        source,
        notes: notes.trim(),
      }
      if (serviceCode === 'SEED_DRILL') payload.crop = crop
      if (params.get('intake_id'))
        payload.intake_id = Number(params.get('intake_id'))
      if (lookedUpFarmer) {
        payload.farmer_id = lookedUpFarmer.id
      } else {
        payload.phone = phone.trim()
        payload.name = farmerName.trim()
        payload.village_id = Number(villageId)
      }
      if (fieldId) {
        payload.field_id = Number(fieldId)
      } else {
        payload.new_field = {
          label: newFieldLabel.trim() || 'Main Field',
          value: String(Number(fieldValue)),
          unit: fieldUnit,
          village_id: Number(villageId),
        }
      }
      return apiJson<{
        booking: { token_no: number; status: string }
        status: string
        queue_position?: number | null
        message_preview?: string
      }>('/api/v1/bookings', { method: 'POST', body: JSON.stringify(payload) })
    },
    onSuccess: (res) => {
      setFormError(null)
      setResult({
        status: res.status || res.booking?.status,
        token_no: res.booking?.token_no,
        queue_position: res.queue_position,
        message_preview: res.message_preview,
      })
      toast.success(`Booking #${res.booking?.token_no} created (${res.status})`)
      void qc.invalidateQueries({ queryKey: ['bookings'] })
      void qc.invalidateQueries({ queryKey: ['queue'] })
      void qc.invalidateQueries({ queryKey: ['intake'] })
    },
    onError: (err) => {
      const msg = getErrorMessage(err)
      setFormError(msg)
      toast.error(msg)
    },
  })

  return (
    <div className="max-w-3xl space-y-5">
      <PageHeader
        title="New Booking"
        subtitle="Single farmer or Sarpanch group booking (20 families at group rate) with Hindi confirmation preview."
        actions={
          <div className="inline-flex rounded-full bg-white border border-border p-1">
            <button
              type="button"
              onClick={() => setMode('single')}
              className={`px-3.5 py-1 rounded-full text-xs font-semibold ${
                mode === 'single'
                  ? 'bg-primary text-primary-foreground'
                  : 'text-foreground'
              }`}
            >
              Single Farmer
            </button>
            <button
              type="button"
              onClick={() => setMode('group')}
              className={`px-3.5 py-1 rounded-full text-xs font-semibold ${
                mode === 'group'
                  ? 'bg-primary text-primary-foreground'
                  : 'text-foreground'
              }`}
            >
              Group (Sarpanch)
            </button>
          </div>
        }
      />

      {mode === 'group' ? (
        <form
          onSubmit={(e) => {
            e.preventDefault()
            groupSubmitMutation.mutate()
          }}
          className="bg-white rounded-2xl border border-border p-6 space-y-4 shadow-soft"
        >
          {formError && (
            <div
              role="alert"
              className="bg-destructive/10 border border-destructive text-destructive rounded-xl p-3 text-sm"
            >
              {formError}
            </div>
          )}
          <div>
            <label
              htmlFor="grp-select"
              className="block text-xs font-medium mb-1"
            >
              Farmer Group
            </label>
            <select
              id="grp-select"
              value={groupId || String(groups[0]?.id || '')}
              onChange={(e) => setGroupId(e.target.value)}
              className="w-full"
            >
              {groups.map((g) => (
                <option key={g.id} value={g.id}>
                  {g.name}{' '}
                  {g.member_count ? `(${g.member_count} families)` : ''}
                </option>
              ))}
            </select>
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div>
              <label className="block text-xs font-medium mb-1">
                Service Type
              </label>
              <select
                value={serviceCode}
                onChange={(e) => setServiceCode(e.target.value)}
                className="w-full"
              >
                {services
                  .filter((s) => s.code !== 'SMALL_TOOL')
                  .map((s) => (
                    <option key={s.code} value={s.code}>
                      {s.name} (base ₹{s.base_rate}/{s.pricing_unit})
                    </option>
                  ))}
              </select>
            </div>
            {serviceCode === 'SEED_DRILL' && (
              <div>
                <label className="block text-xs font-medium mb-1">Crop</label>
                <select
                  value={crop}
                  onChange={(e) => setCrop(e.target.value)}
                  className="w-full"
                >
                  <option value="SOYBEAN">Soybean</option>
                  <option value="WHEAT">Wheat</option>
                </select>
              </div>
            )}
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div>
              <label className="block text-xs font-medium mb-1">
                Window Start (IST)
              </label>
              <input
                type="datetime-local"
                required
                value={windowStart}
                onChange={(e) => setWindowStart(e.target.value)}
                className="w-full"
              />
            </div>
            <div>
              <label className="block text-xs font-medium mb-1">
                Window End (IST)
              </label>
              <input
                type="datetime-local"
                required
                value={windowEnd}
                onChange={(e) => setWindowEnd(e.target.value)}
                className="w-full"
              />
            </div>
          </div>
          <p className="text-xs text-muted-foreground">
            Automatically fans out child bookings for every member family using
            the group&apos;s agreed rate (e.g. Sanwer Sarpanch Group: ₹850/acre
            for Seed Drill).
          </p>
          <div className="flex justify-end gap-2">
            <button
              type="button"
              onClick={() => navigate('/app/bookings')}
              className="px-4 py-2 rounded-lg border border-border text-sm"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={groupSubmitMutation.isPending}
              className="px-6 py-2 rounded-lg bg-primary text-primary-foreground text-sm font-medium"
            >
              {groupSubmitMutation.isPending
                ? 'Creating batch...'
                : 'Create Group Booking'}
            </button>
          </div>
        </form>
      ) : (
        <>
          {result && (
            <div className="bg-white rounded-2xl border-2 border-success p-5 space-y-3 shadow-soft">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="font-display text-2xl text-primary">
                  Booking #{result.token_no} Created
                </div>
                <StatusChip status={result.status} />
              </div>
              {result.queue_position != null && (
                <p className="text-sm text-foreground">
                  Queue position: #{result.queue_position}
                </p>
              )}
              {result.message_preview && (
                <div className="bg-[#DCF8C6] rounded-xl p-3 text-sm whitespace-pre-line text-foreground border border-success/20">
                  <div className="text-[11px] font-semibold text-success mb-1">
                    Hindi WhatsApp Preview
                  </div>
                  {result.message_preview}
                </div>
              )}
              <div className="flex gap-2">
                <button
                  type="button"
                  onClick={() => navigate('/app/bookings')}
                  className="px-4 py-2 rounded-lg bg-primary text-primary-foreground text-sm font-medium"
                >
                  View All Bookings
                </button>
                <button
                  type="button"
                  onClick={() => setResult(null)}
                  className="px-4 py-2 rounded-lg border border-border text-sm"
                >
                  Create Another
                </button>
              </div>
            </div>
          )}

          <form
            onSubmit={(e) => {
              e.preventDefault()
              submitMutation.mutate()
            }}
            className="bg-white rounded-2xl border border-border p-6 space-y-5 shadow-soft"
          >
            {formError && (
              <div
                role="alert"
                className="bg-destructive/10 border border-destructive text-destructive rounded-xl p-3 text-sm"
              >
                {formError}
              </div>
            )}

            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 items-end">
              <div className="sm:col-span-2">
                <label
                  htmlFor="bk-phone"
                  className="block text-xs font-medium mb-1"
                >
                  Farmer Phone
                </label>
                <input
                  id="bk-phone"
                  type="tel"
                  required
                  value={phone}
                  onChange={(e) => setPhone(e.target.value)}
                  placeholder="10-digit mobile number"
                  className="w-full"
                />
              </div>
              <button
                type="button"
                onClick={handleLookup}
                className="px-4 py-2.5 rounded-lg bg-secondary text-secondary-foreground text-sm font-semibold hover:opacity-90"
              >
                Lookup Farmer
              </button>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <div>
                <label
                  htmlFor="bk-name"
                  className="block text-xs font-medium mb-1"
                >
                  Farmer Name
                </label>
                <input
                  id="bk-name"
                  type="text"
                  required
                  disabled={!!lookedUpFarmer}
                  value={farmerName}
                  onChange={(e) => setFarmerName(e.target.value)}
                  placeholder="Full name"
                  className="w-full disabled:bg-muted/40"
                />
              </div>
              <div>
                <label
                  htmlFor="bk-village"
                  className="block text-xs font-medium mb-1"
                >
                  Village
                </label>
                <select
                  id="bk-village"
                  required
                  value={villageId}
                  onChange={(e) => setVillageId(e.target.value)}
                  className="w-full"
                >
                  {villages.map((v) => (
                    <option key={v.id} value={v.id}>
                      {v.name}{' '}
                      {v.bigha_acres ? `(1 bigha=${v.bigha_acres} ac)` : ''}
                    </option>
                  ))}
                </select>
              </div>
            </div>

            {lookedUpFarmer?.fields && lookedUpFarmer.fields.length > 0 && (
              <div>
                <label
                  htmlFor="bk-field"
                  className="block text-xs font-medium mb-1"
                >
                  Existing Field
                </label>
                <select
                  id="bk-field"
                  value={fieldId}
                  onChange={(e) => setFieldId(e.target.value)}
                  className="w-full"
                >
                  <option value="">+ Add new field below</option>
                  {lookedUpFarmer.fields.map((f) => (
                    <option key={f.id} value={f.id}>
                      {f.label} — {f.area_acres} acres ({f.entered_value}{' '}
                      {f.entered_unit})
                    </option>
                  ))}
                </select>
              </div>
            )}

            {!fieldId && (
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 bg-background rounded-xl p-4 border border-border">
                <div>
                  <label
                    htmlFor="bk-flabel"
                    className="block text-xs font-medium mb-1"
                  >
                    Field Label
                  </label>
                  <input
                    id="bk-flabel"
                    type="text"
                    value={newFieldLabel}
                    onChange={(e) => setNewFieldLabel(e.target.value)}
                    className="w-full"
                  />
                </div>
                <div>
                  <label
                    htmlFor="bk-fval"
                    className="block text-xs font-medium mb-1"
                  >
                    Area Value
                  </label>
                  <input
                    id="bk-fval"
                    type="number"
                    step="0.01"
                    min="0.1"
                    required
                    value={fieldValue}
                    onChange={(e) => setFieldValue(e.target.value)}
                    className="w-full"
                  />
                </div>
                <div>
                  <label
                    htmlFor="bk-funit"
                    className="block text-xs font-medium mb-1"
                  >
                    Unit
                  </label>
                  <select
                    id="bk-funit"
                    value={fieldUnit}
                    onChange={(e) =>
                      setFieldUnit(
                        e.target.value as 'BIGHA' | 'ACRE' | 'HECTARE'
                      )
                    }
                    className="w-full"
                  >
                    <option value="BIGHA">Bigha</option>
                    <option value="ACRE">Acre</option>
                    <option value="HECTARE">Hectare</option>
                  </select>
                </div>
                <div className="sm:col-span-3 text-xs font-semibold text-primary">
                  Converted area:{' '}
                  {convertedAcres
                    ? `${convertedAcres} acres`
                    : 'Calculating...'}
                </div>
              </div>
            )}

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <div>
                <label
                  htmlFor="bk-svc"
                  className="block text-xs font-medium mb-1"
                >
                  Service Type
                </label>
                <select
                  id="bk-svc"
                  value={serviceCode}
                  onChange={(e) => setServiceCode(e.target.value)}
                  className="w-full"
                >
                  {services
                    .filter((s) => s.code !== 'SMALL_TOOL')
                    .map((s) => (
                      <option key={s.code} value={s.code}>
                        {s.name} (₹{s.base_rate}/{s.pricing_unit})
                      </option>
                    ))}
                </select>
              </div>
              {serviceCode === 'SEED_DRILL' ? (
                <div>
                  <label
                    htmlFor="bk-crop"
                    className="block text-xs font-medium mb-1"
                  >
                    Crop
                  </label>
                  <select
                    id="bk-crop"
                    value={crop}
                    onChange={(e) => setCrop(e.target.value)}
                    className="w-full"
                  >
                    <option value="SOYBEAN">Soybean</option>
                    <option value="WHEAT">Wheat</option>
                  </select>
                </div>
              ) : (
                <div>
                  <label
                    htmlFor="bk-source"
                    className="block text-xs font-medium mb-1"
                  >
                    Source
                  </label>
                  <select
                    id="bk-source"
                    value={source}
                    onChange={(e) => setSource(e.target.value)}
                    className="w-full"
                  >
                    <option value="CALL">Phone Call</option>
                    <option value="MISSED_CALL">Missed Call</option>
                    <option value="WHATSAPP">WhatsApp</option>
                    <option value="WALK_IN">Walk-in</option>
                  </select>
                </div>
              )}
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <div>
                <label
                  htmlFor="bk-start"
                  className="block text-xs font-medium mb-1"
                >
                  Window Start (IST)
                </label>
                <input
                  id="bk-start"
                  type="datetime-local"
                  required
                  value={windowStart}
                  onChange={(e) => setWindowStart(e.target.value)}
                  className="w-full"
                />
              </div>
              <div>
                <label
                  htmlFor="bk-end"
                  className="block text-xs font-medium mb-1"
                >
                  Window End (IST)
                </label>
                <input
                  id="bk-end"
                  type="datetime-local"
                  required
                  value={windowEnd}
                  onChange={(e) => setWindowEnd(e.target.value)}
                  className="w-full"
                />
              </div>
            </div>

            <div>
              <label
                htmlFor="bk-notes"
                className="block text-xs font-medium mb-1"
              >
                Notes
              </label>
              <textarea
                id="bk-notes"
                rows={2}
                value={notes}
                onChange={(e) => setNotes(e.target.value)}
                placeholder="Optional notes"
                className="w-full"
              />
            </div>

            <div className="flex justify-end gap-2">
              <button
                type="button"
                onClick={() => navigate('/app/bookings')}
                className="px-4 py-2 rounded-lg border border-border text-sm"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={submitMutation.isPending}
                className="px-6 py-2 rounded-lg bg-primary text-primary-foreground text-sm font-medium hover:opacity-90 disabled:opacity-50"
              >
                {submitMutation.isPending ? 'Creating...' : 'Create Booking'}
              </button>
            </div>
          </form>
        </>
      )}
    </div>
  )
}
