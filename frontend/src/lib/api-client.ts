import type { ApiError } from './api-types'

export const ACCESS_TOKEN_KEY = 'dharti-access-token'
export const REFRESH_TOKEN_KEY = 'dharti-refresh-token'
export const USER_KEY = 'dharti-user'

export const AUTH_EXPIRED_EVENT = 'dharti:auth-expired'
export const ACCOUNT_RESTRICTED_EVENT = 'dharti:account-restricted'

export function getAccessToken(): string | null {
  return localStorage.getItem(ACCESS_TOKEN_KEY)
}

export function getRefreshToken(): string | null {
  return localStorage.getItem(REFRESH_TOKEN_KEY)
}

export function clearAuthStorage(): void {
  localStorage.removeItem(ACCESS_TOKEN_KEY)
  localStorage.removeItem(REFRESH_TOKEN_KEY)
  localStorage.removeItem(USER_KEY)
}

export function normalizeApiError(status: number, body: unknown): ApiError {
  if (
    body &&
    typeof body === 'object' &&
    'error' in body &&
    typeof (body as ApiError).error === 'object' &&
    (body as ApiError).error?.message
  ) {
    return body as ApiError
  }
  if (status === 401) {
    return {
      error: {
        code: 'UNAUTHENTICATED',
        message: 'Your session has expired. Please log in again.',
      },
    }
  }
  if (status === 403) {
    return {
      error: {
        code: 'FORBIDDEN',
        message: 'You do not have permission to perform this action.',
      },
    }
  }
  if (status === 404) {
    return {
      error: {
        code: 'NOT_FOUND',
        message: 'Requested resource was not found.',
      },
    }
  }
  if (status === 429) {
    return {
      error: {
        code: 'VALIDATION_ERROR',
        message: 'Too many requests. Please wait a moment and try again.',
      },
    }
  }
  if (status >= 500) {
    return {
      error: {
        code: 'BUSINESS_RULE',
        message: 'Server is temporarily unavailable. Please try again.',
      },
    }
  }
  return {
    error: {
      code: 'BUSINESS_RULE',
      message: 'Request failed. Please try again.',
    },
  }
}

let refreshPromise: Promise<string | null> | null = null

export async function refreshAccessToken(): Promise<string | null> {
  if (refreshPromise) return refreshPromise
  refreshPromise = (async () => {
    const refresh = getRefreshToken()
    if (!refresh) return null
    try {
      const resp = await fetch('/api/v1/auth/refresh', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ refresh }),
      })
      if (!resp.ok) {
        clearAuthStorage()
        return null
      }
      const data = (await resp.json()) as { access?: string }
      if (!data?.access) {
        clearAuthStorage()
        return null
      }
      localStorage.setItem(ACCESS_TOKEN_KEY, data.access)
      return data.access
    } catch {
      return null
    } finally {
      refreshPromise = null
    }
  })()
  return refreshPromise
}

export async function authenticatedFetch(
  url: string,
  options: RequestInit = {},
  retry = true
): Promise<Response> {
  const token = getAccessToken()
  const headers = new Headers(options.headers)
  if (token) {
    headers.set('Authorization', `Bearer ${token}`)
  }
  if (
    options.body &&
    !(options.body instanceof FormData) &&
    !headers.has('Content-Type')
  ) {
    headers.set('Content-Type', 'application/json')
  }

  const response = await fetch(url, { ...options, headers })

  if (response.status === 403) {
    // Peek body without consuming caller's Response stream.
    void response
      .clone()
      .json()
      .then((b: unknown) => {
        if (
          b &&
          typeof b === 'object' &&
          'error' in b &&
          (b as ApiError).error?.code === 'ACCOUNT_RESTRICTED'
        ) {
          window.dispatchEvent(new CustomEvent(ACCOUNT_RESTRICTED_EVENT))
        }
      })
      .catch(() => {})
  }

  if (response.status === 401 && retry && getRefreshToken()) {
    const newAccess = await refreshAccessToken()
    if (newAccess) {
      const retryHeaders = new Headers(options.headers)
      retryHeaders.set('Authorization', `Bearer ${newAccess}`)
      if (
        options.body &&
        !(options.body instanceof FormData) &&
        !retryHeaders.has('Content-Type')
      ) {
        retryHeaders.set('Content-Type', 'application/json')
      }
      return fetch(url, { ...options, headers: retryHeaders })
    }
    clearAuthStorage()
    window.dispatchEvent(new CustomEvent(AUTH_EXPIRED_EVENT))
  }

  return response
}

export async function apiJson<T>(
  url: string,
  options: RequestInit = {}
): Promise<T> {
  let response: Response
  try {
    response = await authenticatedFetch(url, options)
  } catch {
    throw {
      error: {
        code: 'BUSINESS_RULE',
        message:
          'Cannot reach server. Please check your connection and try again.',
      },
    } satisfies ApiError
  }

  let body: unknown = null
  const contentType = response.headers.get('content-type') || ''
  if (contentType.includes('application/json')) {
    body = await response.json().catch(() => null)
  } else if (response.status !== 204) {
    const text = await response.text().catch(() => '')
    body = text ? { error: { code: 'BUSINESS_RULE', message: text } } : null
  }

  if (!response.ok) {
    throw normalizeApiError(response.status, body)
  }
  return body as T
}
