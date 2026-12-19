jest.mock('../../config/api', () => ({ API_URL: 'http://api.test' }));

import { FALLBACK_MESSAGE, ask, isLocalFallback, looksLikeQuestion, needsConfirm, runConfirmed } from '../assistantClient';

const res = (status: number, body: unknown = {}) => ({ ok: status < 300, status, json: async () => body });

beforeEach(() => {
  (global as any).fetch = jest.fn();
});

describe('assistantClient.ask', () => {
  it('posts q and context and returns the answer', async () => {
    (global.fetch as jest.Mock).mockResolvedValue(res(200, { intent: 'locate', answer: [], chips: [], citations: [] }));
    const r = await ask('where is T0001', { titleId: 'T0001', topic: null, roadmapId: null, intent: null });
    expect(isLocalFallback(r)).toBe(false);
    const [url, init] = (global.fetch as jest.Mock).mock.calls[0];
    expect(url).toBe('http://api.test/v1/assistant/ask');
    expect(JSON.parse(init.body)).toEqual({ q: 'where is T0001', context: { titleId: 'T0001', topic: null, roadmapId: null, intent: null } });
  });

  it.each([
    [503, 'unavailable'],
    [429, 'rate_limited'],
    [422, 'bad_query'],
    [500, 'unavailable']
  ])('HTTP %s falls back to local search (%s)', async (status, reason) => {
    (global.fetch as jest.Mock).mockResolvedValue(res(status, { detail: 'x' }));
    expect(await ask('hello')).toEqual({ fallback: 'local', reason });
    expect(FALLBACK_MESSAGE[reason as keyof typeof FALLBACK_MESSAGE]).toBeTruthy();
  });

  it('network error and timeout fall back to local search', async () => {
    (global.fetch as jest.Mock).mockRejectedValue(new TypeError('offline'));
    expect(await ask('hello')).toEqual({ fallback: 'local', reason: 'network' });
    (global.fetch as jest.Mock).mockRejectedValue(Object.assign(new Error('abort'), { name: 'AbortError' }));
    expect(await ask('hello')).toEqual({ fallback: 'local', reason: 'timeout' });
  });
});

describe('writes only after confirmation', () => {
  it('confirm flag is set only on request_book and add_stage', () => {
    expect(needsConfirm({ type: 'request_book', title: 'X', confirm: true })).toBe(true);
    expect(needsConfirm({ type: 'add_stage', roadmapId: 'devops', title: 'K8s', confirm: true })).toBe(true);
    expect(needsConfirm({ type: 'open_title', titleId: 'T0001' })).toBe(false);
  });

  it('runConfirmed calls the V8 endpoints and refuses other actions', async () => {
    (global.fetch as jest.Mock).mockResolvedValue(res(200, {}));
    await runConfirmed({ type: 'request_book', title: 'Clean Code', confirm: true });
    await runConfirmed({ type: 'add_stage', roadmapId: 'devops', title: 'Kubernetes', confirm: true });
    const urls = (global.fetch as jest.Mock).mock.calls.map((c) => c[0]);
    expect(urls).toEqual(['http://api.test/v1/requests', 'http://api.test/v1/roadmaps/custom-stage']);
    await expect(runConfirmed({ type: 'open_loans' })).rejects.toThrow('not_a_confirmed_action');
  });
});

describe('looksLikeQuestion', () => {
  it('keeps plain keyword searches local', () => {
    expect(looksLikeQuestion('thermodynamics')).toBe(false);
    expect(looksLikeQuestion('galvin os')).toBe(false);
    expect(looksLikeQuestion('where is galvin')).toBe(true);
    expect(looksLikeQuestion('books on operating systems please')).toBe(true);
    expect(looksLikeQuestion('deadlocks?')).toBe(true);
  });
});
