export async function authenticatedFetch(
  url: string,
  options?: RequestInit
): Promise<Response> {
  const token = localStorage.getItem('dharti-access-token')
  const headers = {
    ...options?.headers,
    'Authorization': token ? `Bearer ${token}` : '',
  }

  return fetch(url, {
    ...options,
    headers,
  })
}
