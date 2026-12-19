jest.mock('../../config/api', () => ({ API_URL: 'http://api.test' }));

import { ApiError, apiFetch, onSessionExpired } from '../apiClient';
import { clearTokens, getAccessToken, setTokens } from '../tokenStore';

const okJson = (body: unknown, status = 200) => ({ ok: status >= 200 && status < 300, status, json: async () => body });
const f = () => global.fetch as jest.Mock;

beforeEach(async () => {
  await clearTokens();
  (global as any).fetch = jest.fn();
});

describe('apiFetch', () => {
  it('adds a bearer token when signed in', async () => {
    await setTokens('TOK', 'REF');
    f().mockResolvedValue(okJson({ a: 1 }));
    await apiFetch('/v1/me');
    const [url, init] = f().mock.calls[0];
    expect(url).toBe('http://api.test/v1/me');
    expect(init.headers.Authorization).toBe('Bearer TOK');
  });

  it('omits Authorization when signed out or auth:false', async () => {
    f().mockResolvedValue(okJson({}));
    await apiFetch('/v1/x');
    expect(f().mock.calls[0][1].headers.Authorization).toBeUndefined();
    await setTokens('TOK', 'REF');
    await apiFetch('/v1/x', { auth: false });
    expect(f().mock.calls[1][1].headers.Authorization).toBeUndefined();
  });

  it('refreshes once on 401 and retries with the new token', async () => {
    await setTokens('OLD', 'REF');
    f().mockResolvedValueOnce(okJson({}, 401))
      .mockResolvedValueOnce(okJson({ accessToken: 'NEW', refreshToken: 'REF2' }))
      .mockResolvedValueOnce(okJson({ ok: 1 }));
    await expect(apiFetch('/v1/me')).resolves.toEqual({ ok: 1 });
    expect(f().mock.calls[1][0]).toBe('http://api.test/v1/auth/refresh');
    expect(f().mock.calls[2][1].headers.Authorization).toBe('Bearer NEW');
  });

  it('a refused refresh token ends the session; a server error does not', async () => {
    const expired = jest.fn();
    const off = onSessionExpired(expired);
    await setTokens('OLD', 'REF');
    f().mockResolvedValueOnce(okJson({}, 401)).mockResolvedValueOnce(okJson({}, 500));
    await expect(apiFetch('/v1/me')).rejects.toMatchObject({ status: 401 });
    expect(await getAccessToken()).toBe('OLD');
    expect(expired).not.toHaveBeenCalled();
    f().mockResolvedValueOnce(okJson({}, 401)).mockResolvedValueOnce(okJson({}, 401));
    await expect(apiFetch('/v1/me')).rejects.toMatchObject({ status: 401 });
    expect(await getAccessToken()).toBeNull();
    expect(expired).toHaveBeenCalledTimes(1);
    off();
  });

  it('throws ApiError with status and detail on non-2xx', async () => {
    f().mockResolvedValue(okJson({ detail: 'email_not_verified' }, 403));
    await expect(apiFetch('/v1/me')).rejects.toMatchObject({ status: 403, code: 'email_not_verified' });
    f().mockResolvedValue(okJson({}, 500));
    const e: any = await apiFetch('/v1/me').catch((x) => x);
    expect(e).toBeInstanceOf(ApiError);
    expect(e.code).toBe('http_error');
  });

  it('maps an unparseable error body to http_error', async () => {
    f().mockResolvedValue({ ok: false, status: 502, json: async () => { throw new Error('x'); } });
    await expect(apiFetch('/x')).rejects.toMatchObject({ status: 502, code: 'http_error' });
  });

  it('aborts after timeoutMs with ApiError(0, timeout)', async () => {
    f().mockImplementation(
      (_u: string, init: { signal: AbortSignal }) =>
        new Promise((_res, rej) => {
          init.signal.addEventListener('abort', () => rej(Object.assign(new Error('aborted'), { name: 'AbortError' })));
        })
    );
    await expect(apiFetch('/slow', { timeoutMs: 20 })).rejects.toMatchObject({ status: 0, code: 'timeout' });
  });

  it('maps network errors to ApiError(0, network)', async () => {
    f().mockRejectedValue(new TypeError('Network request failed'));
    await expect(apiFetch('/x')).rejects.toMatchObject({ status: 0, code: 'network' });
  });
});
