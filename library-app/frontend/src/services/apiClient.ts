import { API_URL } from '../config/api';
import { EDITION } from '../config/edition';
import { clearTokens, getAccessToken, getRefreshToken, setTokens } from './tokenStore';

export class ApiError extends Error {
  constructor(public status: number, public code: string, message?: string, public extra?: Record<string, unknown>) {
    super(message ?? code);
    this.name = 'ApiError';
  }

  /** Field issues of a 422 content_invalid response as [field, code] pairs. */
  get issues(): [string, string][] {
    const v = this.extra?.issues;
    return Array.isArray(v) ? (v as [string, string][]) : [];
  }
}

export class EditionError extends Error {
  code = 'not_in_free_edition';
  constructor(public path: string) {
    super('not_in_free_edition');
    this.name = 'EditionError';
  }
}

/** No-op in the unified local/deployed backend mode (kept for test compatibility). */
export function assertFreeEditionAllows(path: string, backendUrl: string, adminLocal: boolean, edition: string = EDITION): void {
  if (edition !== 'free') return;
  const loopback = /^https?:\/\/(127\.0\.0\.1|localhost|\[::1\])(:\d+)?$/;
  const ok = adminLocal && loopback.test(backendUrl) && (path.startsWith('/v1/admin/') || path.startsWith('/v1/dev/'));
  if (!ok) throw new EditionError(path);
}

type ApiInit = RequestInit & { timeoutMs?: number; auth?: boolean; _retried?: boolean };

let refreshInFlight: Promise<boolean> | null = null;

async function tryRefresh(): Promise<boolean> {
  if (refreshInFlight) return refreshInFlight;
  refreshInFlight = (async () => {
    try {
      const rt = await getRefreshToken();
      if (!rt) return false;
      const res = await fetch(`${API_URL}/v1/auth/refresh`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ refreshToken: rt }),
      });
      if (!res.ok) {
        await clearTokens();
        return false;
      }
      const data = await res.json();
      if (data?.accessToken && data?.refreshToken) {
        await setTokens(data.accessToken, data.refreshToken);
        return true;
      }
      return false;
    } catch {
      return false;
    } finally {
      refreshInFlight = null;
    }
  })();
  return refreshInFlight;
}

/**
 * Fetch wrapper for the FastAPI backend. Attaches the JWT access token and transparently
 * refreshes it once on HTTP 401 before retrying.
 */
export async function apiFetch<T = unknown>(path: string, init: ApiInit = {}): Promise<T> {
  const { timeoutMs = 10000, auth: useAuth = true, _retried = false, headers, ...rest } = init;
  const hdrs: Record<string, string> = { ...((headers as Record<string, string>) || {}) };

  if (useAuth) {
    const token = await getAccessToken();
    if (token) {
      hdrs.Authorization = `Bearer ${token}`;
    }
  }
  if (rest.body && typeof rest.body === 'string' && !hdrs['Content-Type']) {
    hdrs['Content-Type'] = 'application/json';
  }

  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  let res: Response;
  try {
    res = await fetch(`${API_URL}${path}`, { ...rest, headers: hdrs, signal: controller.signal });
  } catch (err: any) {
    throw err?.name === 'AbortError' ? new ApiError(0, 'timeout') : new ApiError(0, 'network', err?.message);
  } finally {
    clearTimeout(timer);
  }

  if (res.status === 401 && useAuth && !_retried && !path.startsWith('/v1/auth/')) {
    const refreshed = await tryRefresh();
    if (refreshed) {
      return apiFetch<T>(path, { ...init, _retried: true });
    }
  }

  if (!res.ok) {
    let code = 'http_error';
    let extra: Record<string, unknown> | undefined;
    try {
      const body = await res.json();
      if (typeof body?.detail === 'string') code = body.detail;
      if (body && typeof body === 'object') {
        const { detail: _detail, ...restBody } = body as Record<string, unknown>;
        if (Object.keys(restBody).length) extra = restBody;
      }
    } catch {
      // keep default code
    }
    throw new ApiError(res.status, code, undefined, extra);
  }
  if (res.status === 204) return undefined as T;
  return (await res.json()) as T;
}
