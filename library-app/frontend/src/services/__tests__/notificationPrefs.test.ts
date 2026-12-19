const mockFetch = jest.fn();
jest.mock('../apiClient', () => ({ apiFetch: (...a: unknown[]) => mockFetch(...a) }));

import { getNotificationPrefs, setNotificationPrefs } from '../statsRepository';

beforeEach(() => jest.clearAllMocks());

it('defaults both switches to on when the user doc has no prefs', async () => {
  mockFetch.mockResolvedValue({ name: 'A' });
  expect(await getNotificationPrefs()).toEqual({ push: true, email: true });
});

it('reads partial prefs with the missing key on', async () => {
  mockFetch.mockResolvedValue({ notificationPrefs: { push: false } });
  expect(await getNotificationPrefs()).toEqual({ push: false, email: true });
});

it('writes only notificationPrefs on the user doc', async () => {
  mockFetch.mockResolvedValue({});
  await setNotificationPrefs({ push: false, email: true });
  const [path, init] = mockFetch.mock.calls[0];
  expect([path, init.method, JSON.parse(init.body)]).toEqual(['/v1/users/me', 'PATCH', { notificationPrefs: { push: false, email: true } }]);
});
