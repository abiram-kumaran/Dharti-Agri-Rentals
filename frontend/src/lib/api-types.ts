// TEMP: replaced by generated types from `make api-types` once backend OpenAPI schema is finalized
// Hand-written from docs/05_API_SPEC.md for bootstrap development
// Delete this comment once make api-types is integrated

export type UserRole = 'OWNER' | 'MANAGER' | 'MECHANIC' | 'OPERATOR' | 'FARMER'

// Auth
export interface User {
  id: number
  phone: string
  name: string
  role: UserRole
  employment_status?: 'ACTIVE' | 'SUSPENDED' | 'TERMINATED'
  status_reason?: string
  operator_id?: number | null
  created_at: string
  updated_at: string
}

export interface AuthResponse {
  access: string
  refresh: string
  user: User
}

export interface LoginRequest {
  phone: string
  password: string
}

export interface TokenRefreshRequest {
  refresh: string
}

export interface HealthResponse {
  status: 'healthy' | 'degraded'
  database: string
  worker: string
}

// Error format (all endpoints)
export interface ApiError {
  error: {
    code:
      | 'VALIDATION_ERROR'
      | 'UNAUTHENTICATED'
      | 'FORBIDDEN'
      | 'ACCOUNT_RESTRICTED'
      | 'NOT_FOUND'
      | 'SLOT_TAKEN'
      | 'VERSION_CONFLICT'
      | 'BUSINESS_RULE'
    message: string
    fields?: Record<string, string[]>
    alternatives?: Array<{
      machine?: { id: number; name: string }
      operator?: { id: number; name: string }
      start?: string
      end?: string
    }>
    rule?: string
  }
}

// Farmers & Fields
export interface Farmer {
  id: number
  phone: string
  name: string
  village_id: number
  created_at: string
  updated_at: string
}

export interface Field {
  id: number
  farmer_id: number
  label: string
  value: string
  unit: string
  area_acres: string
  village_id: number
  created_at: string
  updated_at: string
}

export interface FarmerLookupResponse {
  farmer?: Farmer
  fields?: Field[]
}

export interface Village {
  id: number
  name: string
  district: string
  bigha_factor: string
}

export interface UnitsConvertRequest {
  district?: string
  village?: string
  value: string
  unit: string
}

export interface UnitsConvertResponse {
  value_acres: string
  original_value: string
  original_unit: string
}

// Service & Catalog
export interface ServiceType {
  id: number
  code: string
  name: string
  description: string
  status: 'ACTIVE' | 'INACTIVE'
}

export interface Machine {
  id: number
  name: string
  type: string
  status: 'AVAILABLE' | 'OUT_OF_SERVICE' | 'UNDER_MAINTENANCE'
  hours_since_service: number
  rate_per_hour?: string
  created_at: string
  updated_at: string
}

export interface Operator {
  id: number
  name: string
  phone: string
  status: 'ACTIVE' | 'ON_LEAVE' | 'RETIRED'
  rate_per_hour?: string
  created_at: string
  updated_at: string
}

export interface Group {
  id: number
  name: string
  sarpanch_name: string
  created_at: string
  updated_at: string
}

// Intake & Bookings
export interface Intake {
  id: number
  phone: string
  name?: string
  status: 'OPEN' | 'CONVERTED' | 'CLOSED'
  source: 'CALL' | 'MISSED_CALL' | 'WHATSAPP' | 'WALK_IN'
  audio_url?: string
  created_at: string
  updated_at: string
}

export interface Booking {
  id: number
  farmer_id: number
  field_id: number
  service_type_id: number
  status: 'CONFIRMED' | 'WAITLISTED' | 'CANCELLED'
  window_start: string
  window_end: string
  source: string
  notes?: string
  intake_id?: number
  created_at: string
  queue_position?: number
  estimated_start?: string
}

export interface BookingCreateRequest {
  farmer_id?: number
  phone?: string
  name?: string
  village_id?: number
  field_id?: number
  new_field?: {
    label: string
    value: string
    unit: string
    village_id: number
  }
  service_type: number
  crop?: string
  window_start: string
  window_end: string
  source: string
  notes?: string
  intake_id?: number
}

export interface BookingCreateResponse {
  booking: Booking
  status: 'CONFIRMED' | 'WAITLISTED'
  assignment?: Assignment
  queue_position?: number
  estimated_start?: string
  message_preview: string
}

// Scheduling & Queue
export interface Assignment {
  id: number
  booking_id: number
  machine_id: number
  operator_id: number
  scheduled_start: string
  scheduled_end: string
  status: 'PENDING' | 'STARTED' | 'COMPLETED' | 'CANCELLED'
  version: number
  created_at: string
  updated_at: string
}

export interface QueueItem {
  id: number
  booking_id: number
  position: number
  priority_tier: number
  token: string
  farmer_name: string
  village: string
  service: string
  eta?: string
  status: string
}

export interface ScheduleBlockRequest {
  from: string
  to: string
  resource: 'machine' | 'operator'
}

// Jobs & Operations
export interface Job {
  id: number
  assignment_id: number
  status: 'STARTED' | 'COMPLETED' | 'BILLED' | 'DISPUTED'
  start_hour_meter: number
  end_hour_meter?: number
  recorded_area_acres?: string
  area_method?: 'CLAIMED' | 'GPS' | 'MANUAL'
  created_at: string
  updated_at: string
}

export interface JobStartRequest {
  client_uuid: string
  assignment_id: number
  start_hour_meter: number
  client_recorded_at: string
  lat?: number
  lng?: number
}

export interface JobFinishRequest {
  end_hour_meter: number
  recorded_area_acres: string
  area_method: 'CLAIMED' | 'GPS' | 'MANUAL'
  ended_at: string
  finish_photo: Blob
}

export interface JobConfirmRequest {
  method: 'ON_SCREEN' | 'OTP' | 'STAFF_OVERRIDE'
  otp?: string
  reason?: string
}

export interface JobConfirmResponse {
  job: Job
  invoice: Invoice
}

// Invoicing & Payments
export interface Invoice {
  id: number
  invoice_no: string
  farmer_id: number
  status: 'UNPAID' | 'PARTIAL' | 'PAID'
  total_amount: string
  outstanding: string
  due_date: string
  created_at: string
  updated_at: string
}

export interface Payment {
  id: number
  invoice_id: number
  amount: string
  method: 'CASH' | 'UPI' | 'AFTER_HARVEST'
  reference?: string
  created_at: string
  idempotency_key?: string
}

export interface PaymentRequest {
  invoice_id: number
  amount: string
  method: 'CASH' | 'UPI' | 'AFTER_HARVEST'
  reference?: string
  idempotency_key?: string
}

// Reports & Dashboard
export interface DashboardMetrics {
  income: string
  cost: string
  profit: string
  utilisation: number
  date_range: string
}

export interface FarmerStatement {
  farmer_id: number
  total_billed: string
  total_paid: string
  outstanding: string
  invoices: Invoice[]
}

// Pagination
export interface PaginatedResponse<T> {
  results: T[]
  count: number
  next?: string
  previous?: string
}

// Field errors mapping
export type FieldErrors = Record<string, string[]>
