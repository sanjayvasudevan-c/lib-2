import { ApiError, apiFetch } from './apiClient';

const send = (method: string) => <T = unknown>(path: string, body?: unknown, timeoutMs?: number) =>
  apiFetch<T>(path, { method, ...(body === undefined ? {} : { body: JSON.stringify(body) }), ...(timeoutMs ? { timeoutMs } : {}) });

export const apiGet = <T = unknown>(path: string) => apiFetch<T>(path);
export const apiPost = send('POST');
export const apiPut = send('PUT');
export const apiPatch = send('PATCH');
export const apiDelete = send('DELETE');

/** `?a=1&b=x` from the defined values ('' when there are none). */
export function qs(params: Record<string, string | number | boolean | null | undefined>): string {
  const parts = Object.entries(params)
    .filter(([, v]) => v !== undefined && v !== null && v !== '')
    .map(([k, v]) => `${k}=${encodeURIComponent(String(v))}`);
  return parts.length ? `?${parts.join('&')}` : '';
}

export const seg = encodeURIComponent;

/** The document, or null when the server says it does not exist. */
export async function getOrNull<T>(path: string): Promise<T | null> {
  try {
    return await apiFetch<T>(path);
  } catch (e) {
    if (e instanceof ApiError && e.status === 404) return null;
    throw e;
  }
}
