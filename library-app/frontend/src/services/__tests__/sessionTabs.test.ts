/** Reload and two-tab session handling on web. */
jest.mock('../../config/api', () => ({ API_URL: 'http://api.test' }));
jest.mock('react-native', () => ({ Platform: { OS: 'web' } }));

import { apiFetch } from '../apiClient';
import { getAccessToken, getRefreshToken, setTokens } from '../tokenStore';

const store = new Map<string, string>();
(global as any).window = {
  localStorage: {
    getItem: (k: string) => store.get(k) ?? null,
    setItem: (k: string, v: string) => void store.set(k, v),
    removeItem: (k: string) => void store.delete(k)
  }
};
const reply = (body: unknown, status = 200) => ({ ok: status < 300, status, json: async () => body });
const f = () => global.fetch as jest.Mock;

beforeEach(() => {
  store.clear();
  (global as any).fetch = jest.fn();
});

it('refreshes for /v1/auth/me, so a reload after the access token expired stays signed in', async () => {
  await setTokens('OLD', 'REF');
  f().mockResolvedValueOnce(reply({}, 401))
    .mockResolvedValueOnce(reply({ accessToken: 'NEW', refreshToken: 'REF2' }))
    .mockResolvedValueOnce(reply({ uid: 'u' }));
  await expect(apiFetch('/v1/auth/me')).resolves.toEqual({ uid: 'u' });
});

it('does not refresh for a token route', async () => {
  await setTokens('OLD', 'REF');
  f().mockResolvedValue(reply({ detail: 'invalid_credentials' }, 401));
  await expect(apiFetch('/v1/auth/login', { method: 'POST' })).rejects.toMatchObject({ code: 'invalid_credentials' });
  expect(f()).toHaveBeenCalledTimes(1);
});

it('reads tokens another tab wrote instead of a cached copy', async () => {
  await setTokens('A1', 'R1');
  store.set('libnav.accessToken', 'A2');
  store.set('libnav.refreshToken', 'R2');
  expect(await getAccessToken()).toBe('A2');
  expect(await getRefreshToken()).toBe('R2');
});

it('does not spend the refresh token again when another tab already rotated it', async () => {
  await setTokens('OLD', 'REF');
  f().mockImplementationOnce(async () => {
    store.set('libnav.accessToken', 'OTHER-TAB'); // rotated while this request was in flight
    return reply({}, 401);
  }).mockResolvedValueOnce(reply({ ok: 1 }));
  await expect(apiFetch('/v1/me')).resolves.toEqual({ ok: 1 });
  expect(f().mock.calls.map((c) => c[0])).toEqual(['http://api.test/v1/me', 'http://api.test/v1/me']);
  expect(f().mock.calls[1][1].headers.Authorization).toBe('Bearer OTHER-TAB');
});
