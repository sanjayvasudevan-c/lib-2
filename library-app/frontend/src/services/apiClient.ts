import { API_URL } from '../config/api';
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

type ApiInit = RequestInit & {
  timeoutMs?: number;
  auth?: boolean;
  /** How to read a successful body (default JSON). `path` may then also be a pack or audio file. */
  as?: 'text' | 'bytes';
  _retried?: boolean;
};

const sessionExpiredListeners = new Set<() => void>();
/** Fires when the server refuses the refresh token: the stored session is gone. */
export function onSessionExpired(listener: () => void): () => void {
  sessionExpiredListeners.add(listener);
  return () => {
    sessionExpiredListeners.delete(listener);
  };
}

/** Routes that issue or consume tokens: a 401 from them is an answer, not an expired access token. */
const TOKEN_ROUTES = /^\/v1\/auth\/(register|login|refresh|logout|verify-email|resend-verification|forgot-password|reset-password)\b/;

let refreshInFlight: Promise<boolean> | null = null;

/** Refresh tokens are single use, so on web only one tab may rotate at a time (Web Locks, where available). */
function acrossTabs<T>(fn: () => Promise<T>): Promise<T> {
  const locks = (globalThis as any).navigator?.locks;
  return locks?.request ? locks.request('libnav.refresh', fn) : fn();
}

function sessionExpired(): void {
  sessionExpiredListeners.forEach((l) => l());
}

/** `used` is the access token the failed request carried. */
async function tryRefresh(used: string | null): Promise<boolean> {
  if (refreshInFlight) return refreshInFlight;
  refreshInFlight = acrossTabs(async () => {
    try {
      const current = await getAccessToken();
      if (used && current && current !== used) return true; // another tab has already refreshed
      const rt = await getRefreshToken();
      if (!rt) {
        if (used) sessionExpired(); // signed out elsewhere
        return false;
      }
      const res = await fetch(`${API_URL}/v1/auth/refresh`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ refreshToken: rt }),
      });
      if (!res.ok) {
        // Only a refused token ends the session; a server error is retried later.
        if (res.status === 401 || res.status === 403) {
          if ((await getRefreshToken()) !== rt) return true; // rotated meanwhile by another tab
          await clearTokens();
          sessionExpired();
        }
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
  });
  return refreshInFlight;
}

/**
 * Fetch wrapper for the FastAPI backend. Attaches the JWT access token and transparently
 * refreshes it once on HTTP 401 before retrying.
 */
export async function apiFetch<T = unknown>(path: string, init: ApiInit = {}): Promise<T> {
  const { timeoutMs = 10000, auth: useAuth = true, as, _retried = false, headers, ...rest } = init;
  const hdrs: Record<string, string> = { ...((headers as Record<string, string>) || {}) };

  let token: string | null = null;
  if (useAuth) {
    token = await getAccessToken();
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

  if (res.status === 401 && useAuth && !_retried && !TOKEN_ROUTES.test(path)) {
    const refreshed = await tryRefresh(token);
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
  if (as === 'text') return (await res.text()) as T;
  if (as === 'bytes') return new Uint8Array(await res.arrayBuffer()) as T;
  return (await res.json()) as T;
}
