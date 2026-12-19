import { FieldValues, UseFormSetError, Path } from 'react-hook-form'
import { ApiError } from './api-types'

/**
 * Shared error mapper: transforms API error responses into react-hook-form field errors
 * Handles SLOT_TAKEN 409 by showing alternatives in a toast
 */

export function mapApiErrorToFormErrors<T extends FieldValues>(
  error: ApiError,
  setError: UseFormSetError<T>
): void {
  if (!error?.error) {
    // Generic fallback
    setError('root' as Path<T>, {
      type: 'manual',
      message: 'An error occurred. Please try again.',
    })
    return
  }

  const { code, message, fields } = error.error

  if (code === 'SLOT_TAKEN' && error.error.alternatives) {
    // Handle alternatives separately; caller should show in toast
    setError('root' as Path<T>, {
      type: 'manual',
      message: message || 'This slot is not available',
    })
    return
  }

  // Map field-level errors
  if (fields && Object.keys(fields).length > 0) {
    Object.entries(fields).forEach(([fieldName, errors]) => {
      setError(fieldName as Path<T>, {
        type: 'manual',
        message: errors[0] || 'Invalid field',
      })
    })
  } else {
    // No field errors; set root error
    setError('root' as Path<T>, {
      type: 'manual',
      message: message || 'Please correct the highlighted fields.',
    })
  }
}

/**
 * Extract alternatives from SLOT_TAKEN error for display
 */
export function getSlotAlternatives(error: ApiError) {
  return error?.error?.alternatives || []
}

/**
 * Check if error is a specific code
 */
export function isErrorCode(error: unknown, code: string): boolean {
  return (error as ApiError)?.error?.code === code
}

/**
 * User-facing error message from API error
 */
export function getErrorMessage(error: unknown): string {
  if (!error) return 'An error occurred'
  if (typeof error === 'string') return error
  const apiError = error as ApiError
  return apiError?.error?.message || 'An error occurred. Please try again.'
}
