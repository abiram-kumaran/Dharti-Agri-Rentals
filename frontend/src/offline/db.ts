import Dexie, { type Table } from 'dexie'

export interface CachedAssignment {
  id: number
  payload: unknown
  cached_at: string
}

export interface QueuedAction {
  client_uuid: string
  type: 'START' | 'IDLE' | 'FUEL' | 'FINISH' | 'CONFIRM' | 'DISPUTE'
  url: string
  payload: Record<string, unknown>
  client_recorded_at: string
  status: 'PENDING' | 'SYNCING' | 'DONE' | 'FAILED' | 'CONFLICT'
  attempts: number
  error?: string
}

class DhartiOperatorDB extends Dexie {
  assignments!: Table<CachedAssignment, number>
  actions!: Table<QueuedAction, string>

  constructor() {
    super('dharti-op')
    this.version(1).stores({
      assignments: 'id, cached_at',
      actions: 'client_uuid, status, client_recorded_at',
    })
  }
}

export const opDb = new DhartiOperatorDB()

