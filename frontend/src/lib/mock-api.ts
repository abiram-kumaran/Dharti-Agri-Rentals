// @ts-expect-error msw types
import { setupWorker, http, HttpResponse } from 'msw'
import type {
  User,
  AuthResponse,
  HealthResponse,
  QueueItem,
  Booking,
  BookingCreateResponse,
} from './api-types'

// Mock data
const mockUsers: Record<string, { password: string; user: User }> = {
  '9876500001': {
    password: 'demo1234',
    user: {
      id: 1,
      phone: '9876500001',
      name: 'Rajesh Sharma',
      role: 'OWNER',
      created_at: '2026-01-01T00:00:00Z',
      updated_at: '2026-01-01T00:00:00Z',
    },
  },
  '9876500002': {
    password: 'demo1234',
    user: {
      id: 2,
      phone: '9876500002',
      name: 'Priya Verma',
      role: 'MANAGER',
      created_at: '2026-01-01T00:00:00Z',
      updated_at: '2026-01-01T00:00:00Z',
    },
  },
  '9876500003': {
    password: 'demo1234',
    user: {
      id: 3,
      phone: '9876500003',
      name: 'Arun Kumar',
      role: 'MECHANIC',
      created_at: '2026-01-01T00:00:00Z',
      updated_at: '2026-01-01T00:00:00Z',
    },
  },
  '9876500004': {
    password: 'demo1234',
    user: {
      id: 4,
      phone: '9876500004',
      name: 'Suresh Singh',
      role: 'OPERATOR',
      created_at: '2026-01-01T00:00:00Z',
      updated_at: '2026-01-01T00:00:00Z',
    },
  },
}

const mockQueueItems: QueueItem[] = [
  {
    id: 1,
    booking_id: 101,
    position: 1,
    priority_tier: 1,
    token: 'DAR001',
    farmer_name: 'Ramesh',
    village: 'Jabalpur',
    service: 'Ploughing',
    eta: '10:30 AM',
    status: 'CONFIRMED',
  },
  {
    id: 2,
    booking_id: 102,
    position: 2,
    priority_tier: 2,
    token: 'DAR002',
    farmer_name: 'Geeta',
    village: 'Bhopal',
    service: 'Seed Drill',
    eta: '11:45 AM',
    status: 'CONFIRMED',
  },
  {
    id: 3,
    booking_id: 103,
    position: 3,
    priority_tier: 3,
    token: 'DAR003',
    farmer_name: 'Vikram',
    village: 'Jabalpur',
    service: 'Ploughing',
    eta: '1:15 PM',
    status: 'WAITLISTED',
  },
]

export const handlers = [
  // Health check
  http.get('/api/v1/health', () => {
    return HttpResponse.json({
      status: 'healthy',
      database: 'ok',
      worker: 'ok',
    } as HealthResponse)
  }),

  // Login
  http.post('/api/v1/auth/login', async ({ request }) => {
    const body = (await request.json()) as { phone: string; password: string }
    const mockUser = mockUsers[body.phone]

    if (!mockUser || mockUser.password !== body.password) {
      return HttpResponse.json(
        {
          error: {
            code: 'UNAUTHENTICATED',
            message: 'Invalid phone or password',
            fields: {
              phone: ['Enter a valid 10-digit mobile number.'],
            },
          },
        },
        { status: 401 }
      )
    }

    return HttpResponse.json({
      access: 'mock-access-token-' + mockUser.user.id,
      refresh: 'mock-refresh-token-' + mockUser.user.id,
      user: mockUser.user,
    } as AuthResponse)
  }),

  // Token refresh
  http.post('/api/v1/auth/refresh', () => {
    return HttpResponse.json({
      access: 'mock-access-token-refreshed',
      refresh: 'mock-refresh-token-refreshed',
      user: mockUsers['9876500001'].user,
    } as AuthResponse)
  }),

  // Queue list (public)
  http.get('/api/v1/queue', () => {
    return HttpResponse.json({
      results: mockQueueItems,
      count: mockQueueItems.length,
    })
  }),

  // Create booking
  http.post('/api/v1/bookings', () => {
    return HttpResponse.json({
      booking: {
        id: 999,
        farmer_id: 1,
        field_id: 1,
        service_type_id: 1,
        status: 'CONFIRMED',
        window_start: '2026-12-20T06:00:00Z',
        window_end: '2026-12-20T18:00:00Z',
        source: 'WALK_IN',
        created_at: new Date().toISOString(),
      } as Booking,
      status: 'CONFIRMED',
      queue_position: 4,
      estimated_start: '2026-12-20T14:00:00Z',
      message_preview: 'आपकी बुकिंग की पुष्टि हुई। आपका टोकन DAR004 है।',
    } as BookingCreateResponse)
  }),
]

export const worker = setupWorker(...handlers)
