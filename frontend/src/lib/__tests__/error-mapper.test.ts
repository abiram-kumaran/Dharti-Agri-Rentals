import { describe, it, expect, vi } from 'vitest'
import {
  mapApiErrorToFormErrors,
  getErrorMessage,
  isErrorCode,
} from '../error-mapper'
import { ApiError } from '../api-types'

describe('error-mapper', () => {
  const mockSetError = vi.fn()

  describe('mapApiErrorToFormErrors', () => {
    it('should map field-level errors', () => {
      const error: ApiError = {
        error: {
          code: 'VALIDATION_ERROR',
          message: 'Validation failed',
          fields: {
            phone: ['Invalid phone number'],
            email: ['Email already exists'],
          },
        },
      }

      mapApiErrorToFormErrors(error, mockSetError)

      expect(mockSetError).toHaveBeenCalledWith('phone', {
        type: 'manual',
        message: 'Invalid phone number',
      })
      expect(mockSetError).toHaveBeenCalledWith('email', {
        type: 'manual',
        message: 'Email already exists',
      })
    })

    it('should handle SLOT_TAKEN error', () => {
      const error: ApiError = {
        error: {
          code: 'SLOT_TAKEN',
          message: 'This slot is not available',
          alternatives: [
            {
              machine: { id: 1, name: 'Tractor A' },
              operator: { id: 1, name: 'Operator 1' },
              start: '2026-12-20T10:00:00Z',
              end: '2026-12-20T12:00:00Z',
            },
          ],
        },
      }

      mapApiErrorToFormErrors(error, mockSetError)

      expect(mockSetError).toHaveBeenCalledWith('root', {
        type: 'manual',
        message: 'This slot is not available',
      })
    })

    it('should set root error when no field errors', () => {
      const error: ApiError = {
        error: {
          code: 'VALIDATION_ERROR',
          message: 'Please correct the highlighted fields.',
        },
      }

      mapApiErrorToFormErrors(error, mockSetError)

      expect(mockSetError).toHaveBeenCalledWith('root', {
        type: 'manual',
        message: 'Please correct the highlighted fields.',
      })
    })
  })

  describe('getErrorMessage', () => {
    it('should extract message from API error', () => {
      const error: ApiError = {
        error: {
          code: 'VALIDATION_ERROR',
          message: 'Invalid input',
        },
      }

      expect(getErrorMessage(error)).toBe('Invalid input')
    })

    it('should return fallback for unknown error', () => {
      expect(getErrorMessage(null)).toBe('An error occurred')
      expect(getErrorMessage(undefined)).toBe('An error occurred')
    })

    it('should handle string errors', () => {
      expect(getErrorMessage('Something went wrong')).toBe(
        'Something went wrong'
      )
    })
  })

  describe('isErrorCode', () => {
    it('should identify error code', () => {
      const error: ApiError = {
        error: {
          code: 'SLOT_TAKEN',
          message: 'Not available',
        },
      }

      expect(isErrorCode(error, 'SLOT_TAKEN')).toBe(true)
      expect(isErrorCode(error, 'VALIDATION_ERROR')).toBe(false)
    })
  })
})
