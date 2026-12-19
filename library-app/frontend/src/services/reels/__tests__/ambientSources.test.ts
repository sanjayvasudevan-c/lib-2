const mockFetch = jest.fn();
jest.mock('../../apiClient', () => ({ apiFetch: (...a: unknown[]) => mockFetch(...a) }));

import { ClipSink, resetAmbientForTests, resolveAmbientSource } from '../ambientSources';

const memorySink = (): ClipSink & { saved: Record<string, Uint8Array> } => {
  const saved: Record<string, Uint8Array> = {};
  return { saved, cached: (id) => (saved[id] ? `file:///${id}.m4a` : null), save: (id, b) => { saved[id] = b; return `file:///${id}.m4a`; } };
};
const server = (tracks: unknown[]) => (path: string) => {
  if (path === '/v1/config/ambient') return Promise.resolve({ tracks });
  if (path === '/v1/packs/ambient/soft-pad.m4a') return Promise.resolve(new Uint8Array([1, 2, 3]));
  return Promise.reject(new Error('not_found'));
};

beforeEach(() => { mockFetch.mockReset(); resetAmbientForTests(); });

describe('ambient sources', () => {
  it('an https track resolves to that url, no clip read', async () => {
    mockFetch.mockImplementation(server([{ id: 'soft-pad', url: 'https://x/y.m4a' }]));
    expect(await resolveAmbientSource('soft-pad', memorySink())).toBe('https://x/y.m4a');
    expect(mockFetch).toHaveBeenCalledTimes(1);
  });

  it('an API clip is downloaded once, cached, and the second unmute reads nothing', async () => {
    mockFetch.mockImplementation(server([{ id: 'soft-pad', url: '/v1/packs/ambient/soft-pad.m4a' }]));
    const sink = memorySink();
    expect(await resolveAmbientSource('soft-pad', sink)).toBe('file:///soft-pad.m4a');
    expect(Array.from(sink.saved['soft-pad'])).toEqual([1, 2, 3]);
    expect(mockFetch).toHaveBeenCalledTimes(2); // config/ambient + the clip
    expect(await resolveAmbientSource('soft-pad', sink)).toBe('file:///soft-pad.m4a');
    expect(mockFetch).toHaveBeenCalledTimes(2);
  });

  it('unknown track, missing clip, bad clip path and read errors resolve to null', async () => {
    mockFetch.mockImplementation(server([{ id: 'a', url: '/v1/packs/ambient/a.m4a' }, { id: 'b', url: '/v1/admin/x' }, { id: 'c' }]));
    const sink = memorySink();
    for (const id of ['nope', 'a', 'b', 'c']) expect(await resolveAmbientSource(id, sink)).toBeNull();
    resetAmbientForTests();
    mockFetch.mockRejectedValue(new Error('offline'));
    expect(await resolveAmbientSource('a', sink)).toBeNull();
  });
});
