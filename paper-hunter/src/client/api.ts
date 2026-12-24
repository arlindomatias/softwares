export class ApiError extends Error {
  constructor(message: string, readonly status: number) {
    super(message)
  }
}

export const OFFLINE = 0

export async function api<T>(path: string, method = 'GET', body?: unknown): Promise<T> {
  let response: Response
  try {
    response = await fetch(path, {
      method,
      headers: body === undefined ? undefined : { 'content-type': 'application/json' },
      body: body === undefined ? undefined : JSON.stringify(body),
    })
  } catch {
    throw new ApiError('You are offline', OFFLINE)
  }
  if (response.status === 204) return undefined as T
  const data: any = await response.json().catch(() => ({ error: `The server returned HTTP ${response.status}` }))
  if (!response.ok) {
    if (response.status === 401) window.dispatchEvent(new Event('signed-out'))
    throw new ApiError(data.error ?? 'Something went wrong', response.status)
  }
  return data as T
}

export const messageOf = (error: unknown) => (error instanceof Error ? error.message : String(error))
