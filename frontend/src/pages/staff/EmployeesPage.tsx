import { useEffect, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  Ban,
  CalendarOff,
  CheckCircle2,
  PauseCircle,
  Pencil,
  Plus,
  RotateCcw,
  Shield,
  ShieldAlert,
  UserCheck,
  UserCog,
  Wrench,
  X,
} from 'lucide-react'
import { toast } from 'sonner'
import { useAuth } from '@/lib/auth-context'
import { apiJson } from '@/lib/api-client'
import { getErrorMessage } from '@/lib/error-mapper'
import {
  ErrorBanner,
  LoadingCard,
  PageHeader,
  formatINR,
} from '@/components/ui/DataUI'

type EmploymentStatus = 'ACTIVE' | 'SUSPENDED' | 'TERMINATED'

interface StaffRow {
  id: number
  name: string
  phone: string
  role: string
  is_active: boolean
  employment_status: EmploymentStatus
  status_reason: string
  created_at: string
}

interface OperatorRow {
  id: number
  name: string
  phone: string | null
  user: number | null
  hourly_wage: string
  home_village: number | null
  home_village_name: string | null
  is_active: boolean
  employment_status: EmploymentStatus
  status_reason: string
}

interface EmployeesResponse {
  managers: StaffRow[]
  mechanics: StaffRow[]
  operators: OperatorRow[]
}

interface VillageOption {
  id: number
  name: string
}

interface StatusTarget {
  userId: number
  name: string
  roleLabel: string
  nextStatus: EmploymentStatus
}

interface LeaveTarget {
  userId: number | null
  operatorId?: number
  name: string
  roleLabel: string
}

function EmploymentBadge({ status }: { status: EmploymentStatus }) {
  if (status === 'SUSPENDED') {
    return (
      <span className="inline-flex items-center rounded-full bg-amber-100 border border-amber-300 px-2.5 py-0.5 text-[11px] font-semibold text-amber-800">
        Suspended
      </span>
    )
  }
  if (status === 'TERMINATED') {
    return (
      <span className="inline-flex items-center rounded-full bg-red-100 border border-red-200 px-2.5 py-0.5 text-[11px] font-semibold text-red-700">
        Terminated
      </span>
    )
  }
  return (
    <span className="inline-flex items-center rounded-full bg-emerald-50 border border-emerald-200 px-2.5 py-0.5 text-[11px] font-semibold text-emerald-700">
      Active
    </span>
  )
}

function IconButton({
  title,
  onClick,
  tone = 'neutral',
  children,
}: {
  title: string
  onClick: () => void
  tone?: 'neutral' | 'leave' | 'suspend' | 'terminate' | 'reactivate'
  children: React.ReactNode
}) {
  const styles: Record<string, string> = {
    neutral: 'border-border bg-white text-foreground hover:bg-muted',
    leave: 'border-primary/30 bg-secondary/60 text-primary hover:bg-secondary',
    suspend: 'border-amber-300 bg-amber-50 text-amber-800 hover:bg-amber-100',
    terminate: 'border-red-200 bg-red-50 text-red-700 hover:bg-red-100',
    reactivate:
      'border-emerald-200 bg-emerald-50 text-emerald-700 hover:bg-emerald-100',
  }
  return (
    <button
      type="button"
      title={title}
      aria-label={title}
      onClick={onClick}
      className={`inline-flex items-center justify-center w-8 h-8 rounded-lg border transition-colors ${styles[tone]}`}
    >
      {children}
    </button>
  )
}

function Modal({
  title,
  subtitle,
  icon,
  tone = 'default',
  onClose,
  children,
}: {
  title: string
  subtitle?: string
  icon?: React.ReactNode
  tone?: 'default' | 'amber' | 'red' | 'emerald'
  onClose: () => void
  children: React.ReactNode
}) {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [onClose])

  const headerBg =
    tone === 'red'
      ? 'bg-red-50 border-red-200 text-red-900'
      : tone === 'amber'
        ? 'bg-amber-50 border-amber-200 text-amber-900'
        : tone === 'emerald'
          ? 'bg-emerald-50 border-emerald-200 text-emerald-900'
          : 'bg-muted/30 border-border text-primary'

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/45 p-4 backdrop-blur-[1px]"
      role="dialog"
      aria-modal="true"
      onClick={onClose}
    >
      <div
        className="w-full max-w-md rounded-2xl bg-white shadow-xl border border-border overflow-hidden"
        onClick={(e) => e.stopPropagation()}
      >
        <div
          className={`px-5 py-4 border-b flex items-start justify-between gap-3 ${headerBg}`}
        >
          <div>
            <h3 className="text-base font-semibold flex items-center gap-2">
              {icon}
              {title}
            </h3>
            {subtitle && (
              <p className="text-xs opacity-80 mt-0.5 leading-relaxed">
                {subtitle}
              </p>
            )}
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close modal"
            className="w-7 h-7 rounded-lg inline-flex items-center justify-center hover:bg-black/10 flex-shrink-0"
          >
            <X size={16} />
          </button>
        </div>
        <div className="p-5">{children}</div>
      </div>
    </div>
  )
}

export default function EmployeesPage() {
  const { user } = useAuth()
  const qc = useQueryClient()
  const isOwner = user?.role === 'OWNER'
  const canManageStaff = user?.role === 'OWNER' || user?.role === 'MANAGER'

  const [tab, setTab] = useState<'managers' | 'mechanics' | 'operators'>(
    user?.role === 'OWNER' ? 'managers' : 'operators'
  )
  const [lastSuccess, setLastSuccess] = useState<string | null>(null)
  const [modalError, setModalError] = useState<string | null>(null)

  // Add forms
  const [activeForm, setActiveForm] = useState<
    null | 'manager' | 'mechanic' | 'operator'
  >(null)
  const [mgrName, setMgrName] = useState('')
  const [mgrPhone, setMgrPhone] = useState('')
  const [mgrPassword, setMgrPassword] = useState('')

  const [mechName, setMechName] = useState('')
  const [mechPhone, setMechPhone] = useState('')
  const [mechPassword, setMechPassword] = useState('')

  const [opName, setOpName] = useState('')
  const [opWage, setOpWage] = useState('120')
  const [opVillageId, setOpVillageId] = useState('')
  const [opPhone, setOpPhone] = useState('')
  const [opPassword, setOpPassword] = useState('')

  // Leave modal
  const [leaveTarget, setLeaveTarget] = useState<LeaveTarget | null>(null)
  const [leaveStart, setLeaveStart] = useState('')
  const [leaveEnd, setLeaveEnd] = useState('')
  const [leaveReason, setLeaveReason] = useState('Personal leave')

  // Status modal
  const [statusTarget, setStatusTarget] = useState<StatusTarget | null>(null)
  const [statusMessage, setStatusMessage] = useState('')

  // Edit modals
  const [editingUser, setEditingUser] = useState<{
    kind: 'managers' | 'mechanics'
    row: StaffRow
  } | null>(null)
  const [editUserName, setEditUserName] = useState('')
  const [editUserPassword, setEditUserPassword] = useState('')

  const [editingOp, setEditingOp] = useState<OperatorRow | null>(null)
  const [editOpName, setEditOpName] = useState('')
  const [editOpWage, setEditOpWage] = useState('')
  const [editOpVillageId, setEditOpVillageId] = useState('')

  const notifySuccess = (msg: string) => {
    setLastSuccess(msg)
    setModalError(null)
    toast.success(msg)
  }

  const notifyError = (err: unknown) => {
    const msg = getErrorMessage(err)
    setModalError(msg)
    toast.error(msg)
  }

  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ['employees'],
    queryFn: () => apiJson<EmployeesResponse>('/api/v1/employees'),
  })

  const { data: villages = [] } = useQuery({
    queryKey: ['villages-employees'],
    queryFn: () => apiJson<VillageOption[]>('/api/v1/villages'),
  })

  const managers = data?.managers || []
  const mechanics = data?.mechanics || []
  const operators = data?.operators || []

  const refreshAll = () => {
    void qc.invalidateQueries({ queryKey: ['employees'] })
    void qc.invalidateQueries({ queryKey: ['operators'] })
    void qc.invalidateQueries({ queryKey: ['outbox'] })
    void qc.invalidateQueries({ queryKey: ['schedule'] })
    void qc.invalidateQueries({ queryKey: ['role-notifications'] })
    void qc.invalidateQueries({ queryKey: ['notifications-badge'] })
  }

  const createManagerMutation = useMutation({
    mutationFn: () =>
      apiJson('/api/v1/employees/managers', {
        method: 'POST',
        body: JSON.stringify({
          name: mgrName.trim(),
          phone: mgrPhone.trim(),
          password: mgrPassword,
        }),
      }),
    onSuccess: () => {
      notifySuccess(`Manager account created for ${mgrName.trim()}.`)
      setActiveForm(null)
      setMgrName('')
      setMgrPhone('')
      setMgrPassword('')
      refreshAll()
    },
    onError: notifyError,
  })

  const createMechanicMutation = useMutation({
    mutationFn: () =>
      apiJson('/api/v1/employees/mechanics', {
        method: 'POST',
        body: JSON.stringify({
          name: mechName.trim(),
          phone: mechPhone.trim(),
          password: mechPassword,
        }),
      }),
    onSuccess: () => {
      notifySuccess(`Mechanic account created for ${mechName.trim()}.`)
      setActiveForm(null)
      setMechName('')
      setMechPhone('')
      setMechPassword('')
      refreshAll()
    },
    onError: notifyError,
  })

  const createOperatorMutation = useMutation({
    mutationFn: () =>
      apiJson('/api/v1/employees/operators', {
        method: 'POST',
        body: JSON.stringify({
          name: opName.trim(),
          hourly_wage: opWage.trim() || '0',
          home_village_id: opVillageId ? Number(opVillageId) : null,
          phone: opPhone.trim() || null,
          password: opPhone.trim() ? opPassword : null,
        }),
      }),
    onSuccess: () => {
      notifySuccess(`Operator "${opName.trim()}" added successfully.`)
      setActiveForm(null)
      setOpName('')
      setOpWage('120')
      setOpVillageId('')
      setOpPhone('')
      setOpPassword('')
      refreshAll()
    },
    onError: notifyError,
  })

  const updateUserMutation = useMutation({
    mutationFn: ({
      kind,
      id,
      body,
    }: {
      kind: 'managers' | 'mechanics'
      id: number
      body: Record<string, unknown>
    }) =>
      apiJson(`/api/v1/employees/${kind}/${id}`, {
        method: 'PATCH',
        body: JSON.stringify(body),
      }),
    onSuccess: () => {
      notifySuccess(`Updated ${editingUser?.row.name || 'employee'}.`)
      setEditingUser(null)
      setEditUserPassword('')
      refreshAll()
    },
    onError: notifyError,
  })

  const updateOperatorMutation = useMutation({
    mutationFn: ({ id, body }: { id: number; body: Record<string, unknown> }) =>
      apiJson(`/api/v1/employees/operators/${id}`, {
        method: 'PATCH',
        body: JSON.stringify(body),
      }),
    onSuccess: () => {
      notifySuccess('Operator updated successfully.')
      setEditingOp(null)
      refreshAll()
    },
    onError: notifyError,
  })

  const leaveMutation = useMutation({
    mutationFn: () => {
      if (!leaveTarget) throw new Error('No employee selected')
      const body = JSON.stringify({
        start: `${leaveStart}:00+05:30`,
        end: `${leaveEnd}:00+05:30`,
        reason: leaveReason.trim(),
      })
      if (leaveTarget.userId) {
        return apiJson(`/api/v1/employees/${leaveTarget.userId}/leave`, {
          method: 'POST',
          body,
        })
      }
      return apiJson(
        `/api/v1/operators/${leaveTarget.operatorId}/unavailability`,
        {
          method: 'POST',
          body,
        }
      )
    },
    onSuccess: () => {
      notifySuccess(
        `Leave recorded for ${leaveTarget?.name} — notification sent & schedule updated.`
      )
      setLeaveTarget(null)
      setLeaveStart('')
      setLeaveEnd('')
      setLeaveReason('Personal leave')
      refreshAll()
    },
    onError: notifyError,
  })

  const statusMutation = useMutation({
    mutationFn: () =>
      apiJson(`/api/v1/employees/${statusTarget?.userId}/status`, {
        method: 'POST',
        body: JSON.stringify({
          status: statusTarget?.nextStatus,
          message: statusMessage.trim(),
        }),
      }),
    onSuccess: () => {
      const verb =
        statusTarget?.nextStatus === 'TERMINATED'
          ? 'terminated'
          : statusTarget?.nextStatus === 'SUSPENDED'
            ? 'suspended'
            : 'reactivated'
      notifySuccess(
        `${statusTarget?.name} ${verb} — notification sent & database updated.`
      )
      setStatusTarget(null)
      setStatusMessage('')
      refreshAll()
    },
    onError: notifyError,
  })

  const openLeave = (target: LeaveTarget) => {
    setModalError(null)
    setLeaveTarget(target)
    setLeaveStart('')
    setLeaveEnd('')
    setLeaveReason('Personal leave')
  }

  const openStatusAction = (target: StatusTarget) => {
    setModalError(null)
    setStatusTarget(target)
    setStatusMessage('')
  }

  const renderActionIcons = ({
    onEdit,
    onLeave,
    canStatusActions,
    status,
    userId,
    name,
    roleLabel,
    fallbackToggle,
  }: {
    onEdit: () => void
    onLeave: () => void
    canStatusActions: boolean
    status: EmploymentStatus
    userId: number | null
    name: string
    roleLabel: string
    fallbackToggle?: { isActive: boolean; onClick: () => void }
  }) => {
    const isSelf = userId !== null && user?.id === userId
    return (
      <div className="inline-flex items-center justify-end gap-1.5">
        <IconButton title={`Edit ${name}`} onClick={onEdit} tone="neutral">
          <Pencil size={14} />
        </IconButton>
        <IconButton
          title={`Grant Leave to ${name}`}
          onClick={onLeave}
          tone="leave"
        >
          <CalendarOff size={14} />
        </IconButton>
        {canStatusActions && userId && !isSelf ? (
          <>
            {status === 'ACTIVE' ? (
              <IconButton
                title={`Suspend ${name}`}
                onClick={() =>
                  openStatusAction({
                    userId,
                    name,
                    roleLabel,
                    nextStatus: 'SUSPENDED',
                  })
                }
                tone="suspend"
              >
                <PauseCircle size={14} />
              </IconButton>
            ) : (
              <IconButton
                title={`Reactivate ${name}`}
                onClick={() =>
                  openStatusAction({
                    userId,
                    name,
                    roleLabel,
                    nextStatus: 'ACTIVE',
                  })
                }
                tone="reactivate"
              >
                <RotateCcw size={14} />
              </IconButton>
            )}
            {status !== 'TERMINATED' && (
              <IconButton
                title={`Terminate ${name}`}
                onClick={() =>
                  openStatusAction({
                    userId,
                    name,
                    roleLabel,
                    nextStatus: 'TERMINATED',
                  })
                }
                tone="terminate"
              >
                <Ban size={14} />
              </IconButton>
            )}
          </>
        ) : (
          !isSelf &&
          fallbackToggle && (
            <IconButton
              title={
                fallbackToggle.isActive
                  ? `Deactivate ${name}`
                  : `Activate ${name}`
              }
              onClick={fallbackToggle.onClick}
              tone={fallbackToggle.isActive ? 'suspend' : 'reactivate'}
            >
              {fallbackToggle.isActive ? (
                <PauseCircle size={14} />
              ) : (
                <RotateCcw size={14} />
              )}
            </IconButton>
          )
        )}
      </div>
    )
  }

  return (
    <div className="space-y-6">
      <PageHeader
        title="Employee"
        subtitle={
          isOwner
            ? `${managers.length} managers · ${mechanics.length} mechanics · ${operators.length} operators — manage accounts, leave, suspend, or terminate.`
            : `${mechanics.length} mechanics · ${operators.length} operators — add and manage operators & mechanics (only the Owner can manage managers).`
        }
        actions={
          <div className="inline-flex rounded-full bg-white border border-border p-1 shadow-sm">
            {(
              [
                ['managers', `Managers (${managers.length})`],
                ['mechanics', `Mechanics (${mechanics.length})`],
                ['operators', `Operators (${operators.length})`],
              ] as const
            ).map(([key, label]) => (
              <button
                key={key}
                type="button"
                onClick={() => setTab(key)}
                className={`px-4 py-1.5 rounded-full text-xs font-semibold transition-colors ${
                  tab === key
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

      {lastSuccess && (
        <div className="rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-900 flex items-center justify-between gap-2">
          <span className="inline-flex items-center gap-2 font-medium">
            <CheckCircle2
              size={16}
              className="text-emerald-700 flex-shrink-0"
            />
            {lastSuccess}
          </span>
          <button
            type="button"
            onClick={() => setLastSuccess(null)}
            className="text-emerald-700 hover:text-emerald-900"
            aria-label="Dismiss"
          >
            <X size={15} />
          </button>
        </div>
      )}

      {/* Compact icon legend */}
      <div className="flex flex-wrap items-center gap-4 text-[11px] text-muted-foreground">
        <span className="inline-flex items-center gap-1.5">
          <Pencil size={12} /> Edit
        </span>
        <span className="inline-flex items-center gap-1.5 text-primary">
          <CalendarOff size={12} /> Leave
        </span>
        <span className="inline-flex items-center gap-1.5 text-amber-700">
          <PauseCircle size={12} /> Suspend
        </span>
        <span className="inline-flex items-center gap-1.5 text-red-700">
          <Ban size={12} /> Terminate
        </span>
        <span className="inline-flex items-center gap-1.5 text-emerald-700">
          <RotateCcw size={12} /> Reactivate
        </span>
      </div>

      {isLoading && <LoadingCard label="Loading employees..." />}
      {error && <ErrorBanner error={error} onRetry={() => void refetch()} />}

      {/* Tab 1: Managers */}
      {tab === 'managers' && (
        <section className="bg-white rounded-2xl border border-border shadow-sm overflow-hidden">
          <div className="px-5 py-4 border-b border-border flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <UserCog size={18} className="text-primary" />
              <h2 className="font-semibold text-primary">Managers</h2>
              <span className="text-xs rounded-full bg-secondary text-primary px-2.5 py-0.5 font-medium">
                {managers.length}
              </span>
            </div>
            {isOwner ? (
              <button
                type="button"
                onClick={() => {
                  setModalError(null)
                  setActiveForm('manager')
                }}
                className="inline-flex items-center gap-1.5 rounded-full bg-primary px-3.5 py-1.5 text-xs font-semibold text-primary-foreground hover:opacity-90"
              >
                <Plus size={14} /> Add Manager
              </button>
            ) : (
              <span className="text-xs text-muted-foreground">
                Read-only — only the Owner can manage or grant leave to managers
              </span>
            )}
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="bg-muted/40 text-left text-xs uppercase text-muted-foreground">
                <tr>
                  <th className="p-3">Name</th>
                  <th className="p-3">Phone</th>
                  <th className="p-3">Status</th>
                  {isOwner && <th className="p-3 text-right">Actions</th>}
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {managers.map((m) => (
                  <tr key={m.id}>
                    <td className="p-3">
                      <div className="font-medium text-foreground">
                        {m.name}
                      </div>
                      {m.status_reason && (
                        <div className="text-xs text-muted-foreground mt-0.5">
                          Note: {m.status_reason}
                        </div>
                      )}
                    </td>
                    <td className="p-3 text-muted-foreground">{m.phone}</td>
                    <td className="p-3">
                      <EmploymentBadge status={m.employment_status} />
                    </td>
                    {isOwner && (
                      <td className="p-3 text-right whitespace-nowrap">
                        {renderActionIcons({
                          onEdit: () => {
                            setModalError(null)
                            setEditingUser({ kind: 'managers', row: m })
                            setEditUserName(m.name)
                            setEditUserPassword('')
                          },
                          onLeave: () =>
                            openLeave({
                              userId: m.id,
                              name: m.name,
                              roleLabel: 'Manager',
                            }),
                          canStatusActions: true,
                          status: m.employment_status,
                          userId: m.id,
                          name: m.name,
                          roleLabel: 'Manager',
                        })}
                      </td>
                    )}
                  </tr>
                ))}
                {!isLoading && managers.length === 0 && (
                  <tr>
                    <td
                      colSpan={isOwner ? 4 : 3}
                      className="p-6 text-center text-muted-foreground"
                    >
                      No managers added yet.
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </section>
      )}

      {/* Tab 2: Mechanics */}
      {tab === 'mechanics' && (
        <section className="bg-white rounded-2xl border border-border shadow-sm overflow-hidden">
          <div className="px-5 py-4 border-b border-border flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <Wrench size={18} className="text-primary" />
              <h2 className="font-semibold text-primary">Mechanics</h2>
              <span className="text-xs rounded-full bg-secondary text-primary px-2.5 py-0.5 font-medium">
                {mechanics.length}
              </span>
            </div>
            <div className="flex items-center gap-3">
              <span className="hidden sm:inline text-xs text-muted-foreground">
                Owner &amp; Manager can edit, grant leave, suspend, or terminate
              </span>
              {canManageStaff && (
                <button
                  type="button"
                  onClick={() => {
                    setModalError(null)
                    setActiveForm('mechanic')
                  }}
                  className="inline-flex items-center gap-1.5 rounded-full bg-primary px-3.5 py-1.5 text-xs font-semibold text-primary-foreground hover:opacity-90"
                >
                  <Plus size={14} /> Add Mechanic
                </button>
              )}
            </div>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="bg-muted/40 text-left text-xs uppercase text-muted-foreground">
                <tr>
                  <th className="p-3">Name</th>
                  <th className="p-3">Phone</th>
                  <th className="p-3">Status</th>
                  {canManageStaff && (
                    <th className="p-3 text-right">Actions</th>
                  )}
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {mechanics.map((m) => (
                  <tr key={m.id}>
                    <td className="p-3">
                      <div className="font-medium text-foreground">
                        {m.name}
                      </div>
                      {m.status_reason && (
                        <div className="text-xs text-muted-foreground mt-0.5">
                          Note: {m.status_reason}
                        </div>
                      )}
                    </td>
                    <td className="p-3 text-muted-foreground">{m.phone}</td>
                    <td className="p-3">
                      <EmploymentBadge status={m.employment_status} />
                    </td>
                    {canManageStaff && (
                      <td className="p-3 text-right whitespace-nowrap">
                        {renderActionIcons({
                          onEdit: () => {
                            setModalError(null)
                            setEditingUser({ kind: 'mechanics', row: m })
                            setEditUserName(m.name)
                            setEditUserPassword('')
                          },
                          onLeave: () =>
                            openLeave({
                              userId: m.id,
                              name: m.name,
                              roleLabel: 'Mechanic',
                            }),
                          canStatusActions: true,
                          status: m.employment_status,
                          userId: m.id,
                          name: m.name,
                          roleLabel: 'Mechanic',
                        })}
                      </td>
                    )}
                  </tr>
                ))}
                {!isLoading && mechanics.length === 0 && (
                  <tr>
                    <td
                      colSpan={canManageStaff ? 4 : 3}
                      className="p-6 text-center text-muted-foreground"
                    >
                      No mechanics added yet.
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </section>
      )}

      {/* Tab 3: Operators */}
      {tab === 'operators' && (
        <section className="bg-white rounded-2xl border border-border shadow-sm overflow-hidden">
          <div className="px-5 py-4 border-b border-border flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <UserCheck size={18} className="text-primary" />
              <h2 className="font-semibold text-primary">Operators</h2>
              <span className="text-xs rounded-full bg-secondary text-primary px-2.5 py-0.5 font-medium">
                {operators.length}
              </span>
            </div>
            <div className="flex items-center gap-3">
              <span className="hidden sm:inline text-xs text-muted-foreground">
                Leave automatically replans conflicting assignments
              </span>
              {canManageStaff && (
                <button
                  type="button"
                  onClick={() => {
                    setModalError(null)
                    setActiveForm('operator')
                  }}
                  className="inline-flex items-center gap-1.5 rounded-full bg-primary px-3.5 py-1.5 text-xs font-semibold text-primary-foreground hover:opacity-90"
                >
                  <Plus size={14} /> Add Operator
                </button>
              )}
            </div>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="bg-muted/40 text-left text-xs uppercase text-muted-foreground">
                <tr>
                  <th className="p-3">Name</th>
                  <th className="p-3">Phone</th>
                  <th className="p-3">Home Village</th>
                  <th className="p-3">Wage</th>
                  <th className="p-3">Status</th>
                  {canManageStaff && (
                    <th className="p-3 text-right">Actions</th>
                  )}
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {operators.map((op) => (
                  <tr key={op.id}>
                    <td className="p-3">
                      <div className="font-medium text-foreground">
                        {op.name}
                      </div>
                      {op.status_reason && (
                        <div className="text-xs text-muted-foreground mt-0.5">
                          Note: {op.status_reason}
                        </div>
                      )}
                    </td>
                    <td className="p-3 text-muted-foreground">
                      {op.phone || '—'}
                    </td>
                    <td className="p-3 text-muted-foreground">
                      {op.home_village_name || '—'}
                    </td>
                    <td className="p-3">{formatINR(op.hourly_wage)}/h</td>
                    <td className="p-3">
                      <EmploymentBadge status={op.employment_status} />
                    </td>
                    {canManageStaff && (
                      <td className="p-3 text-right whitespace-nowrap">
                        {renderActionIcons({
                          onEdit: () => {
                            setModalError(null)
                            setEditingOp(op)
                            setEditOpName(op.name)
                            setEditOpWage(op.hourly_wage)
                            setEditOpVillageId(
                              op.home_village ? String(op.home_village) : ''
                            )
                          },
                          onLeave: () =>
                            openLeave({
                              userId: op.user,
                              operatorId: op.id,
                              name: op.name,
                              roleLabel: 'Operator',
                            }),
                          canStatusActions: true,
                          status: op.employment_status,
                          userId: op.user,
                          name: op.name,
                          roleLabel: 'Operator',
                          fallbackToggle: {
                            isActive: op.is_active,
                            onClick: () =>
                              updateOperatorMutation.mutate({
                                id: op.id,
                                body: { is_active: !op.is_active },
                              }),
                          },
                        })}
                      </td>
                    )}
                  </tr>
                ))}
                {!isLoading && operators.length === 0 && (
                  <tr>
                    <td
                      colSpan={canManageStaff ? 6 : 5}
                      className="p-6 text-center text-muted-foreground"
                    >
                      No operators added yet.
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </section>
      )}

      {/* --- MODALS --- */}

      {/* Suspend / Terminate / Reactivate modal */}
      {statusTarget && (
        <Modal
          title={`${
            statusTarget.nextStatus === 'TERMINATED'
              ? 'Terminate'
              : statusTarget.nextStatus === 'SUSPENDED'
                ? 'Suspend'
                : 'Reactivate'
          } ${statusTarget.roleLabel}`}
          subtitle={`${statusTarget.name} — ${
            statusTarget.nextStatus === 'SUSPENDED'
              ? 'Assignments are paused and this message is sent to their Notifications tab. They can still log in to read it.'
              : statusTarget.nextStatus === 'TERMINATED'
                ? 'Login will be revoked immediately and this message is saved to their Notifications / outbox.'
                : 'Account access will be restored and this message is sent to their Notifications tab.'
          }`}
          icon={
            statusTarget.nextStatus === 'ACTIVE' ? (
              <RotateCcw size={18} />
            ) : (
              <ShieldAlert size={18} />
            )
          }
          tone={
            statusTarget.nextStatus === 'TERMINATED'
              ? 'red'
              : statusTarget.nextStatus === 'SUSPENDED'
                ? 'amber'
                : 'emerald'
          }
          onClose={() => setStatusTarget(null)}
        >
          <form
            onSubmit={(e) => {
              e.preventDefault()
              if (statusMessage.trim().length < 5) {
                setModalError('Enter a message of at least 5 characters.')
                return
              }
              statusMutation.mutate()
            }}
            className="space-y-4"
          >
            <div>
              <label className="block text-xs font-semibold mb-1.5">
                Message to send to {statusTarget.name} *
              </label>
              <textarea
                rows={3}
                autoFocus
                required
                minLength={5}
                value={statusMessage}
                onChange={(e) => {
                  setStatusMessage(e.target.value)
                  setModalError(null)
                }}
                placeholder="Reason / instructions for the employee (min 5 characters)..."
                className="w-full rounded-lg border border-border bg-white px-3 py-2 text-sm focus:border-primary focus:outline-none focus:ring-2 focus:ring-primary/15"
              />
              <div className="text-[11px] text-muted-foreground mt-1">
                {statusMessage.trim().length}/5 min characters
              </div>
            </div>
            {modalError && (
              <div className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-700">
                {modalError}
              </div>
            )}
            <div className="flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setStatusTarget(null)}
                className="px-4 py-2 rounded-lg border border-border bg-white text-xs font-medium hover:bg-muted"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={
                  statusMutation.isPending || statusMessage.trim().length < 5
                }
                className={`px-4 py-2 rounded-lg text-xs font-semibold text-white disabled:opacity-50 ${
                  statusTarget.nextStatus === 'TERMINATED'
                    ? 'bg-red-600 hover:bg-red-700'
                    : statusTarget.nextStatus === 'SUSPENDED'
                      ? 'bg-amber-600 hover:bg-amber-700'
                      : 'bg-emerald-700 hover:bg-emerald-800'
                }`}
              >
                {statusMutation.isPending
                  ? 'Saving...'
                  : 'Confirm & Send Message'}
              </button>
            </div>
          </form>
        </Modal>
      )}

      {/* Grant Leave modal */}
      {leaveTarget && (
        <Modal
          title={`Grant Leave — ${leaveTarget.name}`}
          subtitle="A leave notification is sent to the employee's Notifications tab. Conflicting operator jobs are replanned automatically."
          icon={<CalendarOff size={18} />}
          onClose={() => setLeaveTarget(null)}
        >
          <form
            onSubmit={(e) => {
              e.preventDefault()
              leaveMutation.mutate()
            }}
            className="space-y-4"
          >
            <div>
              <label className="block text-xs font-semibold mb-1">
                Leave Start *
              </label>
              <input
                type="datetime-local"
                autoFocus
                required
                value={leaveStart}
                onChange={(e) => setLeaveStart(e.target.value)}
                className="w-full"
              />
            </div>
            <div>
              <label className="block text-xs font-semibold mb-1">
                Leave End *
              </label>
              <input
                type="datetime-local"
                required
                value={leaveEnd}
                onChange={(e) => setLeaveEnd(e.target.value)}
                className="w-full"
              />
            </div>
            <div>
              <label className="block text-xs font-semibold mb-1">
                Reason *
              </label>
              <input
                type="text"
                required
                value={leaveReason}
                onChange={(e) => setLeaveReason(e.target.value)}
                placeholder="Personal leave / festival"
                className="w-full"
              />
            </div>
            {modalError && (
              <div className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-700">
                {modalError}
              </div>
            )}
            <div className="flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setLeaveTarget(null)}
                className="px-4 py-2 rounded-lg border border-border bg-white text-xs font-medium hover:bg-muted"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={leaveMutation.isPending}
                className="px-4 py-2 rounded-lg bg-primary text-primary-foreground text-xs font-semibold hover:opacity-90 disabled:opacity-50"
              >
                {leaveMutation.isPending ? 'Saving...' : 'Grant Leave & Notify'}
              </button>
            </div>
          </form>
        </Modal>
      )}

      {/* Add Manager / Mechanic modal */}
      {(activeForm === 'manager' || activeForm === 'mechanic') && (
        <Modal
          title={
            activeForm === 'manager'
              ? 'Create Manager Account'
              : 'Create Mechanic Account'
          }
          icon={
            activeForm === 'manager' ? (
              <Shield size={18} />
            ) : (
              <Wrench size={18} />
            )
          }
          onClose={() => setActiveForm(null)}
        >
          <form
            onSubmit={(e) => {
              e.preventDefault()
              if (activeForm === 'manager') createManagerMutation.mutate()
              else createMechanicMutation.mutate()
            }}
            className="space-y-4"
          >
            <div>
              <label className="block text-xs font-semibold mb-1">
                Full Name *
              </label>
              <input
                type="text"
                autoFocus
                required
                minLength={2}
                maxLength={80}
                value={activeForm === 'manager' ? mgrName : mechName}
                onChange={(e) =>
                  activeForm === 'manager'
                    ? setMgrName(e.target.value)
                    : setMechName(e.target.value)
                }
                placeholder={
                  activeForm === 'manager'
                    ? 'e.g. Meena Sharma'
                    : 'e.g. Suresh Kumar'
                }
                className="w-full"
              />
            </div>
            <div>
              <label className="block text-xs font-semibold mb-1">
                Phone (10 digits) *
              </label>
              <input
                type="tel"
                required
                maxLength={10}
                pattern="[6-9][0-9]{9}"
                value={activeForm === 'manager' ? mgrPhone : mechPhone}
                onChange={(e) =>
                  activeForm === 'manager'
                    ? setMgrPhone(e.target.value)
                    : setMechPhone(e.target.value)
                }
                placeholder="98XXXXXXXX"
                className="w-full"
              />
            </div>
            <div>
              <label className="block text-xs font-semibold mb-1">
                Password *
              </label>
              <input
                type="password"
                required
                minLength={8}
                value={activeForm === 'manager' ? mgrPassword : mechPassword}
                onChange={(e) =>
                  activeForm === 'manager'
                    ? setMgrPassword(e.target.value)
                    : setMechPassword(e.target.value)
                }
                placeholder="Min 8 characters"
                className="w-full"
              />
            </div>
            {modalError && (
              <div className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-700">
                {modalError}
              </div>
            )}
            <div className="flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setActiveForm(null)}
                className="px-4 py-2 rounded-lg border border-border bg-white text-xs font-medium hover:bg-muted"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={
                  createManagerMutation.isPending ||
                  createMechanicMutation.isPending
                }
                className="px-4 py-2 rounded-lg bg-primary text-primary-foreground text-xs font-semibold hover:opacity-90 disabled:opacity-50"
              >
                {createManagerMutation.isPending ||
                createMechanicMutation.isPending
                  ? 'Saving...'
                  : activeForm === 'manager'
                    ? 'Save Manager'
                    : 'Save Mechanic'}
              </button>
            </div>
          </form>
        </Modal>
      )}

      {/* Add Operator modal */}
      {activeForm === 'operator' && (
        <Modal
          title="Add New Operator"
          icon={<UserCheck size={18} />}
          onClose={() => setActiveForm(null)}
        >
          <form
            onSubmit={(e) => {
              e.preventDefault()
              createOperatorMutation.mutate()
            }}
            className="space-y-4"
          >
            <div>
              <label className="block text-xs font-semibold mb-1">
                Full Name *
              </label>
              <input
                type="text"
                autoFocus
                required
                minLength={2}
                maxLength={80}
                value={opName}
                onChange={(e) => setOpName(e.target.value)}
                placeholder="e.g. Ravi Verma"
                className="w-full"
              />
            </div>
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="block text-xs font-semibold mb-1">
                  Hourly Wage (₹)
                </label>
                <input
                  type="number"
                  step="0.01"
                  min="0"
                  value={opWage}
                  onChange={(e) => setOpWage(e.target.value)}
                  className="w-full"
                />
              </div>
              <div>
                <label className="block text-xs font-semibold mb-1">
                  Home Village
                </label>
                <select
                  value={opVillageId}
                  onChange={(e) => setOpVillageId(e.target.value)}
                  className="w-full"
                >
                  <option value="">Unassigned</option>
                  {villages.map((v) => (
                    <option key={v.id} value={v.id}>
                      {v.name}
                    </option>
                  ))}
                </select>
              </div>
            </div>
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="block text-xs font-semibold mb-1">
                  Login Phone (optional)
                </label>
                <input
                  type="tel"
                  maxLength={10}
                  pattern="[6-9][0-9]{9}"
                  value={opPhone}
                  onChange={(e) => setOpPhone(e.target.value)}
                  placeholder="98XXXXXXXX"
                  className="w-full"
                />
              </div>
              <div>
                <label className="block text-xs font-semibold mb-1">
                  Password {opPhone.trim() ? '*' : '(optional)'}
                </label>
                <input
                  type="password"
                  minLength={8}
                  required={Boolean(opPhone.trim())}
                  value={opPassword}
                  onChange={(e) => setOpPassword(e.target.value)}
                  placeholder="Min 8 chars"
                  className="w-full"
                />
              </div>
            </div>
            {modalError && (
              <div className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-700">
                {modalError}
              </div>
            )}
            <div className="flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setActiveForm(null)}
                className="px-4 py-2 rounded-lg border border-border bg-white text-xs font-medium hover:bg-muted"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={createOperatorMutation.isPending}
                className="px-4 py-2 rounded-lg bg-primary text-primary-foreground text-xs font-semibold hover:opacity-90 disabled:opacity-50"
              >
                {createOperatorMutation.isPending
                  ? 'Saving...'
                  : 'Save Operator'}
              </button>
            </div>
          </form>
        </Modal>
      )}

      {/* Edit Manager / Mechanic modal */}
      {editingUser && (
        <Modal
          title={`Edit ${editingUser.kind === 'managers' ? 'Manager' : 'Mechanic'}`}
          subtitle={editingUser.row.phone}
          icon={<Pencil size={18} />}
          onClose={() => setEditingUser(null)}
        >
          <form
            onSubmit={(e) => {
              e.preventDefault()
              updateUserMutation.mutate({
                kind: editingUser.kind,
                id: editingUser.row.id,
                body: {
                  name: editUserName.trim(),
                  ...(editUserPassword ? { password: editUserPassword } : {}),
                },
              })
            }}
            className="space-y-4"
          >
            <div>
              <label className="block text-xs font-semibold mb-1">
                Full Name *
              </label>
              <input
                type="text"
                autoFocus
                required
                minLength={2}
                maxLength={80}
                value={editUserName}
                onChange={(e) => setEditUserName(e.target.value)}
                className="w-full"
              />
            </div>
            <div>
              <label className="block text-xs font-semibold mb-1">
                Reset Password (optional)
              </label>
              <input
                type="password"
                minLength={8}
                value={editUserPassword}
                onChange={(e) => setEditUserPassword(e.target.value)}
                placeholder="Leave blank to keep current password"
                className="w-full"
              />
            </div>
            {modalError && (
              <div className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-700">
                {modalError}
              </div>
            )}
            <div className="flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setEditingUser(null)}
                className="px-4 py-2 rounded-lg border border-border bg-white text-xs font-medium hover:bg-muted"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={updateUserMutation.isPending}
                className="px-4 py-2 rounded-lg bg-primary text-primary-foreground text-xs font-semibold hover:opacity-90 disabled:opacity-50"
              >
                {updateUserMutation.isPending ? 'Saving...' : 'Update'}
              </button>
            </div>
          </form>
        </Modal>
      )}

      {/* Edit Operator modal */}
      {editingOp && (
        <Modal
          title={`Edit Operator — ${editingOp.name}`}
          icon={<Pencil size={18} />}
          onClose={() => setEditingOp(null)}
        >
          <form
            onSubmit={(e) => {
              e.preventDefault()
              updateOperatorMutation.mutate({
                id: editingOp.id,
                body: {
                  name: editOpName.trim(),
                  hourly_wage: editOpWage.trim() || '0',
                  home_village_id: editOpVillageId
                    ? Number(editOpVillageId)
                    : null,
                },
              })
            }}
            className="space-y-4"
          >
            <div>
              <label className="block text-xs font-semibold mb-1">
                Full Name *
              </label>
              <input
                type="text"
                autoFocus
                required
                minLength={2}
                maxLength={80}
                value={editOpName}
                onChange={(e) => setEditOpName(e.target.value)}
                className="w-full"
              />
            </div>
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="block text-xs font-semibold mb-1">
                  Hourly Wage (₹)
                </label>
                <input
                  type="number"
                  step="0.01"
                  min="0"
                  value={editOpWage}
                  onChange={(e) => setEditOpWage(e.target.value)}
                  className="w-full"
                />
              </div>
              <div>
                <label className="block text-xs font-semibold mb-1">
                  Home Village
                </label>
                <select
                  value={editOpVillageId}
                  onChange={(e) => setEditOpVillageId(e.target.value)}
                  className="w-full"
                >
                  <option value="">Unassigned</option>
                  {villages.map((v) => (
                    <option key={v.id} value={v.id}>
                      {v.name}
                    </option>
                  ))}
                </select>
              </div>
            </div>
            {modalError && (
              <div className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-700">
                {modalError}
              </div>
            )}
            <div className="flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setEditingOp(null)}
                className="px-4 py-2 rounded-lg border border-border bg-white text-xs font-medium hover:bg-muted"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={updateOperatorMutation.isPending}
                className="px-4 py-2 rounded-lg bg-primary text-primary-foreground text-xs font-semibold hover:opacity-90 disabled:opacity-50"
              >
                {updateOperatorMutation.isPending ? 'Saving...' : 'Update'}
              </button>
            </div>
          </form>
        </Modal>
      )}
    </div>
  )
}
